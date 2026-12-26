from io import StringIO

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Alert, ChatMessage, Delivery, Dht11, EventLog, Incident
from .services import ingest


class PagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    def test_every_page_has_its_address_and_admin_pages_are_protected(self):
        incident = ingest(10, 50).incident
        everyone = ["/", "/mesures/", "/incidents/", f"/incidents/{incident.pk}/"]
        admin = ["/comptes/", "/seuils/", "/journal/"]
        for url in everyone + admin:
            self.assertRedirects(self.client.get(url), f"/login/?next={url}")
        self.client.force_login(User.objects.get(username="operateur1"))
        for url in everyone:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        for url in admin:
            self.assertRedirects(self.client.get(url), "/")
        self.client.force_login(User.objects.get(username="admin"))
        for url in admin:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_incident_list_and_detail(self):
        self.assertEqual(self.client.get("/api/incidents/").status_code, 302)
        for _ in range(22):
            ingest(10, 50)
            ingest(5, 50)
        ingest(5, 90)
        self.client.force_login(User.objects.get(username="operateur1"))
        first = self.client.get("/api/incidents/").json()
        self.assertEqual((first["count"], len(first["incidents"])), (23, 20))
        self.assertEqual(len(self.client.get("/api/incidents/?page=1").json()["incidents"]), 3)
        self.assertEqual(self.client.get("/api/incidents/?kind=humidity").json()["count"], 1)
        detail = self.client.get(f"/api/incidents/{first['incidents'][0]['id']}/").json()
        self.assertEqual((detail["kind"], len(detail["alerts"])), ("humidity", 1))
        self.assertEqual(self.client.get("/api/incidents/9999/").status_code, 404)
        self.assertEqual(len(self.client.get("/dashboard/").json()["incidents"]), 5)


class DemoDataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    @override_settings(DEMO=False)
    def test_never_runs_on_the_real_database(self):
        with self.assertRaises(CommandError):
            call_command("demo_data", remplacer=True, stdout=StringIO())
        self.assertFalse(Dht11.objects.exists())

    @override_settings(DEMO=True, EMAIL_HOST_USER="sender@example.com")
    def test_a_month_of_coherent_history(self):
        ingest(5, 50)
        with self.assertRaises(CommandError):
            call_command("demo_data", stdout=StringIO())
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            call_command("demo_data", remplacer=True, stdout=StringIO())
        self.assertEqual(callbacks, [])                                             # aucun envoi réel programmé
        self.assertEqual(set(Delivery.objects.values_list("status", flat=True)), {"accepté"})
        self.assertGreater(Dht11.objects.count(), 2000)
        self.assertEqual(set(Incident.objects.values_list("kind", flat=True)),
                         {"temperature", "humidity", "offline", "sensor"})
        self.assertEqual(Incident.objects.filter(ended=None).count(), 1)
        self.assertEqual(Incident.objects.filter(milestone=10).count(), 1)          # un seul lot perdu
        self.assertEqual(Alert.objects.filter(incident__milestone=10).values("level").distinct().count(), 3)
        now = timezone.now()
        self.assertFalse(Dht11.objects.filter(dt__gt=now).exists() or EventLog.objects.filter(at__gt=now).exists())
        for message in ChatMessage.objects.select_related("incident"):              # jamais de message hors incident
            self.assertGreaterEqual(message.at, message.incident.started, message.text)
            if message.incident.ended:
                self.assertLessEqual(message.at, message.incident.ended, message.text)
        for incident in Incident.objects.exclude(acked_at=None):
            self.assertGreaterEqual(incident.acked_at, incident.started)
        for user in User.objects.all():
            self.assertTrue(user.duty.level and user.email and user.first_name)
