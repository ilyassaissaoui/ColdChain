from datetime import timedelta
from io import BytesIO, StringIO
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from .models import Incident, Settings, Dht11
from .services import ingest, tick
from .views import anomaly


@override_settings(DEBUG=True, DEMO=True, SENSOR_KEY="test")
class MonitoringTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    def test_api(self):
        data = {"temperature": 5, "humidity": 50}
        self.assertEqual(self.client.post("/post/", data).status_code, 403)
        post = lambda payload: self.client.post("/post/", payload, content_type="application/json", HTTP_X_SENSOR_KEY="test")
        self.assertEqual(post(data).status_code, 201)
        self.assertEqual(self.client.get("/list/").json()["data"][0]["temperature"], 5)
        self.assertEqual(post(dict(data, humidity=101)).status_code, 400)
        self.assertEqual(self.client.post("/api/post", {"temp": 4, "hum": 55}, HTTP_X_SENSOR_KEY="test").status_code, 201)
        self.assertEqual(self.client.get("/api/get").json()["data"][0]["temp"], 4)

    def test_lifecycle(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.get(username="operateur1"))
        self.assertIsNone(ingest(8, 80).incident_id)
        incident = ingest(9, 50).incident
        ingest(13, 55)
        ingest(5, 48)
        self.assertEqual(incident.samples.count(), 3)
        self.assertEqual(incident.alerts.count(), 1)
        for minutes, count in [(59,1),(60,2),(119,2),(120,3),(601,3)]:
            Settings.objects.filter(pk=1).update(offset_minutes=minutes)
            tick()
            tick()
            self.assertEqual(incident.alerts.count(), count)
        url = f"/incidents/{incident.pk}/actions/"
        self.client.post(url, {"message":"Porte vérifiée"})
        self.assertEqual(self.client.post(url, {"message":"Porte réparée","close":"1"}).status_code,200)
        self.assertEqual(self.client.post(url, {"message":"doublon","close":"1"}).status_code,409)
        log = self.client.get("/dashboard/").json()["incidents"][0]
        self.assertTrue(log["destroyed"])
        self.assertEqual(log["peak"],13)
        self.assertEqual(len(log["actions"]),2)
        self.assertEqual(log["alerts"][2]["recipient"],"operateur3")
        self.assertNotEqual(ingest(6, 85).incident_id, incident.pk)

    def test_exports_and_trend(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.get(username="admin"))
        now = timezone.now()
        for i in range(9):
            Dht11.objects.create(dt=now-timedelta(minutes=(8-i)*20),temp=7 if i==8 else 4,hum=50)
        self.assertIn("inhabituel",anomaly())
        period = {"start":(now-timedelta(minutes=1)).isoformat(),"end":(now+timedelta(minutes=1)).isoformat()}
        self.assertEqual(len(self.client.get("/dashboard/",period).json()["data"]),1)
        rows=list(load_workbook(BytesIO(self.client.get("/export/xlsx/",period).content)).active.values)
        self.assertEqual(rows[1][2],7)
        self.assertEqual(len(rows),2)
        self.assertEqual(len(self.client.get("/export/csv/",period).content.decode("utf-8-sig").splitlines()),2)
