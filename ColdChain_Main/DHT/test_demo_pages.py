from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Alert, ChatMessage, Delivery, Dht11, Duty, EventLog, Incident, Sensor, Settings
from .services import ingest


class PagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    def test_every_page_has_its_address_and_admin_pages_are_protected(self):
        incident = ingest(10, 50).incident
        everyone = ["/", "/mesures/", "/incidents/", "/profil/", f"/incidents/{incident.pk}/"]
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
        for alert in Alert.objects.exclude(seen_at=None).select_related("incident"):   # vue après son envoi, pendant l'incident
            self.assertGreaterEqual(alert.seen_at, alert.sent, alert.message)
            self.assertLessEqual(alert.seen_at, alert.incident.ended or now, alert.message)
        current = Incident.objects.get(ended=None)
        self.assertEqual(list(current.alerts.order_by("level").values_list("recipient", flat=True)), ["operateur1", "operateur2"])
        self.assertEqual(sorted(Duty.objects.values_list("level", flat=True)), [1, 2, 3, 4])
        for user in User.objects.all():
            self.assertTrue(user.duty.level and user.email)
            self.assertEqual(user.get_full_name(), "")


class SimulatedHistoryTests(TestCase):
    def run_command(self, **options):
        out = StringIO()
        call_command("donnees_simulees", stdout=out, **options)
        return out.getvalue()

    def test_varied_past_incidents_leave_the_real_one_alone_and_can_be_removed(self):
        call_command("setup_monitor", stdout=StringIO())
        Settings.objects.filter(pk=1).update(temp_max=9)
        real = ingest(19, 64, device_id="FRIGO-LAB-01").incident
        before = (Incident.objects.filter(pk=real.pk).values().get(), Sensor.objects.values().get(), Settings.objects.values().get(),
                  Alert.objects.count(), Delivery.objects.count(), EventLog.objects.count())
        with patch("DHT.notifications.urlopen") as network:
            self.assertIn("1462 mesures et 19 incidents", self.run_command())
        network.assert_not_called()
        simulated = Incident.objects.exclude(pk=real.pk)
        self.assertEqual({k: simulated.filter(kind=k).count() for k, _ in Incident.KINDS},
                         {"temperature": 6, "humidity": 4, "offline": 8, "sensor": 1})
        self.assertFalse(simulated.filter(ended=None).exists())
        self.assertFalse(any(i.excursion_minutes(timezone.now()) >= 600 for i in simulated))
        self.assertEqual(sorted(simulated.filter(kind="temperature").values_list("peak", flat=True)), [13.4, 13.6, 14.1, 14.6, 14.6, 25.7])
        config = Settings.objects.get()
        self.assertEqual((config.temp_min, config.temp_max, config.hum_min, config.hum_max), (15, 25, 35, 70))
        self.assertEqual(Incident.objects.filter(ended=None).get(), real)
        self.assertEqual(simulated.filter(actions__message__startswith="Incident simulé").count(), 19)
        self.assertEqual(EventLog.objects.count(), before[5] + 2)       # seuils et ajout
        self.assertEqual(simulated.filter(messages=None, actions__author__startswith="operateur").count()
                         + simulated.exclude(messages=None).distinct().count(), 19)                     # chacun a son histoire
        self.run_command()      # relancé : rien en double
        self.assertEqual((Incident.objects.count(), Dht11.objects.count()), (20, 1463))
        self.run_command(retirer=True)
        self.assertEqual((Incident.objects.values().get(), Sensor.objects.values().get(),
                          Alert.objects.count(), Delivery.objects.count()), before[:2] + before[3:5])
        self.assertEqual((Dht11.objects.count(), ChatMessage.objects.count()), (1, 0))
        ingest(19, 64)          # la vraie pièce est dans la nouvelle plage : l'incident réel se ferme seul
        self.assertFalse(Incident.objects.filter(ended=None).exists())

    def test_period_in_days_follows_the_clock(self):
        call_command("setup_monitor", stdout=StringIO())
        now = timezone.now()
        for days in (1.5, 20, 45):
            Dht11.objects.create(temp=5, hum=50, dt=now - timedelta(days=days))
        self.client.force_login(User.objects.get(username="operateur1"))
        self.assertEqual([len(self.client.get(url).json()["data"]) for url in ("/dashboard/", "/dashboard/?days=7", "/dashboard/?days=30")], [0, 1, 2])
        for bad in ("0", "91", "abc"):
            self.assertEqual(self.client.get("/dashboard/?days=" + bad).status_code, 400)
        self.assertEqual(self.client.get("/export/csv/?days=30").status_code, 200)
