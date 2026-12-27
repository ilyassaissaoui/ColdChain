from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings

from .models import EventLog, Incident, Sensor, Settings
from .services import clock, ingest, tick


@override_settings(DEMO=True, SENSOR_KEY="test")
class EngineBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    def at(self, minutes):
        """Avance l'horloge de démonstration puis fait passer le moteur, comme « watch »."""
        Settings.objects.filter(pk=1).update(offset_minutes=minutes)
        tick()

    def kinds(self):
        return list(EventLog.objects.order_by("pk").values_list("kind", flat=True))


class AutomaticClosing(EngineBase):
    def test_normal_temperature_ends_the_incident_and_freezes_the_excursion(self):
        incident = ingest(10, 50).incident
        self.at(30)
        ingest(5, 50)
        self.at(900)
        incident.refresh_from_db()
        self.assertIsNotNone(incident.ended)
        self.assertEqual(incident.excursion_minutes(clock()), 30)
        self.assertIn("incident terminé", self.kinds())

    def test_too_cold_is_also_an_incident(self):
        self.assertEqual(ingest(1, 50).incident.kind, Incident.TEMPERATURE)
        ingest(2, 50)
        self.assertFalse(Incident.objects.filter(ended=None).exists())

    def test_nobody_can_close_not_even_the_admin(self):
        incident = ingest(10, 50).incident
        for name in ("operateur1", "operateur2", "admin"):
            self.client.force_login(User.objects.get(username=name))
            response = self.client.post(f"/incidents/{incident.pk}/actions/", {"message": "x", "close": "1"})
            self.assertEqual(response.status_code, 403)
        incident.refresh_from_db()
        self.assertIsNone(incident.ended)

    def test_temperature_back_but_humidity_still_out(self):
        first = ingest(10, 90).incident
        second = ingest(5, 90).incident
        first.refresh_from_db()
        self.assertIsNotNone(first.ended)
        self.assertEqual((second.kind, second.ended), (Incident.HUMIDITY, None))

    def test_humidity_incident_becomes_temperature_and_rings_again(self):
        incident = ingest(5, 90).incident
        self.at(30)
        incident.refresh_from_db()
        self.assertEqual(incident.notifications, 2)
        self.assertEqual(ingest(10, 90).incident_id, incident.pk)
        incident.refresh_from_db()
        self.assertEqual((incident.kind, incident.notifications), (Incident.TEMPERATURE, 3))   # rappel immédiat
        self.assertIn("Température", incident.alerts.get().message)
        self.assertEqual(incident.excursion_minutes(clock()), 0)   # l'humidité seule ne compte pas dans les 10 h


class CallOrder(EngineBase):
    def called(self, incident):
        return list(incident.alerts.order_by("pk").values_list("recipient", flat=True))

    def test_operator_1_then_2_after_an_hour_then_3_after_two(self):
        incident = ingest(10, 50).incident
        seen = {}
        for minutes in range(0, 201, 10):
            self.at(minutes)
            incident.refresh_from_db()
            seen[minutes] = (incident.notifications, incident.level)
        self.assertEqual([seen[m] for m in (0, 10, 20, 50, 60, 110, 120, 200)],
                         [(1, 1), (1, 1), (2, 1), (3, 1), (4, 2), (6, 2), (7, 3), (11, 3)])
        self.assertEqual(self.called(incident), ["operateur1", "operateur2", "operateur3"])

    @override_settings(NOTIFY_EVERY_MINUTES=45)
    def test_the_next_operator_never_waits_for_a_reminder(self):
        incident = ingest(10, 50).incident
        self.at(60)
        self.assertEqual(self.called(incident), ["operateur1", "operateur2"])

    def test_after_a_server_stop_everyone_due_is_called(self):
        incident = ingest(10, 50).incident
        self.at(180)
        self.assertEqual(self.called(incident), ["operateur1", "operateur2", "operateur3"])
        incident.refresh_from_db()
        self.assertEqual(incident.notifications, 2)                 # un seul rappel de rattrapage

    def test_a_new_problem_alerts_at_once_and_only_once(self):
        incident = ingest(15, 50).incident
        sent = lambda: Incident.objects.get(pk=incident.pk).notifications
        self.assertEqual(sent(), 1)                                  # dès la première mesure anormale
        self.at(3)
        ingest(16, 50)
        self.assertEqual(sent(), 1)                                  # même problème : la sonnerie dure déjà
        ingest(1, 50)
        self.assertEqual(sent(), 2)
        self.assertIn("Température 1", incident.alerts.get().message)
        ingest(None, None, sensor_ok=False)
        self.assertEqual(sent(), 3)
        for temp in (15, 1, 15):
            ingest(temp, 50)
        ingest(None, None, sensor_ok=False)
        self.assertEqual(sent(), 3)                                  # déjà signalés
        self.assertEqual(self.called(incident), ["operateur1"])

    def test_a_new_incident_starts_again_with_operator_1(self):
        ingest(10, 50)
        self.at(130)
        ingest(5, 50)
        self.assertEqual(self.called(ingest(10, 50).incident), ["operateur1"])

    def test_excursion_milestones_warn_the_three_operators(self):
        incident = ingest(10, 50).incident
        for minutes, milestone in [(299, 0), (300, 5), (480, 8), (599, 8), (600, 10)]:
            self.at(minutes)
            incident.refresh_from_db()
            self.assertEqual(incident.milestone, milestone, minutes)
        self.assertEqual(incident.alerts.count(), 3)
        self.assertEqual(self.kinds().count("palier d'excursion"), 3)
        self.assertIn("RÉACTIFS COMPROMIS", incident.alerts.get(level=1).message)

    def test_inactive_operators_are_skipped_and_the_admin_is_the_last_resort(self):
        User.objects.filter(username="operateur1").update(is_active=False)
        self.assertEqual(self.called(ingest(10, 50).incident), ["operateur2"])
        ingest(5, 50)
        User.objects.filter(username__startswith="operateur").update(is_active=False)
        self.assertEqual(self.called(ingest(10, 50).incident), ["admin"])


class NodeSupervision(EngineBase):
    def status(self):
        self.client.force_login(User.objects.get(username="operateur1"))
        return self.client.get("/dashboard/").json()["status"]

    def test_dashboard_status(self):
        ingest(5, 50)
        self.assertEqual(self.status(), "normal")
        self.at(61)
        self.assertEqual(self.status(), "offline")
        ingest(None, None, sensor_ok=False)
        self.assertEqual(self.status(), "sensor")
        ingest(12, 50)
        self.assertEqual(self.status(), "alert")
        self.at(200)
        self.assertEqual(self.status(), "alert")

    def test_offline_after_60_minutes_and_closed_when_messages_return(self):
        tick()
        self.assertFalse(Incident.objects.exists())                 # aucun capteur encore branché : pas d'alerte
        ingest(5, 50)
        self.at(59)
        self.assertFalse(Incident.objects.exists())
        self.at(61)
        self.at(62)
        incident = Incident.objects.get()
        self.assertEqual((incident.kind, incident.alerts.count()), (Incident.OFFLINE, 1))
        ingest(5, 50)
        incident.refresh_from_db()
        self.assertIsNotNone(incident.ended)
        self.assertFalse(Sensor.objects.get().offline)

    def test_node_returning_with_a_hot_fridge_opens_a_temperature_incident(self):
        ingest(5, 50)
        self.at(61)
        self.assertEqual(ingest(12, 50).incident.kind, Incident.TEMPERATURE)
        self.assertEqual(Incident.objects.filter(ended=None).count(), 1)

    def test_silence_during_a_temperature_incident_keeps_a_single_incident(self):
        incident = ingest(10, 50).incident
        self.at(61)
        self.assertEqual(Incident.objects.get(), incident)
        self.assertTrue(Sensor.objects.get().offline)
        self.assertIn("nœud hors ligne", self.kinds())

    def test_invalid_reading(self):
        body = {"device_id": "FRIGO-LAB-01", "temperature": None, "humidity": None, "sensor_ok": False, "firmware": "1.1.0"}
        send = lambda payload: self.client.post("/api/measurements/", payload, content_type="application/json",
                                                HTTP_X_DEVICE_KEY="test")
        answer = send(body)
        self.assertEqual(answer.status_code, 201)
        self.assertEqual(answer.json()["limits"], {"temp_min": 2, "temp_max": 8, "hum_min": 30, "hum_max": 80})   # lus par le nœud
        self.assertIn(b'"temp_max":8.0', answer.content)   # format exact cherché par le firmware
        self.assertEqual(Incident.objects.get().kind, Incident.SENSOR)
        self.assertEqual((Sensor.objects.get().device_id, Sensor.objects.get().firmware), ("FRIGO-LAB-01", "1.1.0"))
        self.assertEqual(send({"temperature": None, "humidity": 50}).status_code, 400)
        self.assertEqual(send({"temperature": 5, "humidity": 50}).status_code, 201)
        self.assertFalse(Incident.objects.filter(ended=None).exists())

    def test_invalid_reading_never_ends_a_temperature_incident(self):
        incident = ingest(10, 50).incident
        self.assertEqual(ingest(None, None, sensor_ok=False).incident_id, incident.pk)
        incident.refresh_from_db()
        self.assertIsNone(incident.ended)
