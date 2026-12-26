from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings

from .models import Duty, EventLog, Incident, Sensor, Settings
from .services import acknowledge, clock, ingest, tick


@override_settings(DEMO=True, SENSOR_KEY="test")
class EngineBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    def at(self, minutes):
        """Avance l'horloge de démonstration puis fait passer le moteur, comme « watch »."""
        Settings.objects.filter(pk=1).update(offset_minutes=minutes)
        tick()

    def ack(self, incident, username="operateur1"):
        incident.refresh_from_db()
        return acknowledge(incident, username, clock())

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

    def test_acknowledging_does_not_close(self):
        incident = ingest(10, 50).incident
        self.ack(incident)
        self.assertEqual(ingest(11, 50).incident_id, incident.pk)

    def test_temperature_back_but_humidity_still_out(self):
        first = ingest(10, 90).incident
        second = ingest(5, 90).incident
        first.refresh_from_db()
        self.assertIsNotNone(first.ended)
        self.assertEqual((second.kind, second.ended), (Incident.HUMIDITY, None))

    def test_humidity_incident_becomes_temperature_and_rings_again(self):
        incident = ingest(5, 90).incident
        self.ack(incident)
        self.at(60)
        self.assertEqual(ingest(10, 90).incident_id, incident.pk)
        incident.refresh_from_db()
        self.assertEqual((incident.kind, incident.acked_at), (Incident.TEMPERATURE, None))
        self.assertEqual(incident.excursion_minutes(clock()), 0)   # l'humidité seule ne compte pas dans les 10 h


class Escalation(EngineBase):
    def test_every_20_minutes_then_level_2_after_4_and_level_3_after_8(self):
        incident = ingest(10, 50).incident
        seen = {}
        for minutes in range(0, 181, 10):
            self.at(minutes)
            incident.refresh_from_db()
            seen[minutes] = (incident.notifications, incident.level)
        self.assertEqual([seen[m] for m in (0, 10, 20, 60, 70, 80, 140, 150, 160, 180)],
                         [(1, 1), (1, 1), (2, 1), (4, 1), (4, 1), (5, 2), (8, 2), (8, 2), (9, 3), (10, 3)])

    def test_acknowledgement_stops_everything_then_resumes_after_two_hours(self):
        incident = ingest(10, 50).incident
        self.assertTrue(self.ack(incident))
        self.assertFalse(self.ack(incident, "operateur2"))          # le premier qui prend en charge fait foi
        self.at(119)
        incident.refresh_from_db()
        self.assertEqual((incident.notifications, incident.level), (1, 1))
        self.at(121)
        incident.refresh_from_db()
        self.assertEqual((incident.notifications, incident.level, incident.acked_at), (2, 2, None))

    def test_excursion_milestones_alert_everyone_even_when_acknowledged(self):
        incident = ingest(10, 50).incident
        self.ack(incident)
        for minutes, milestone in [(299, 0), (300, 5), (480, 8), (599, 8), (600, 10)]:
            incident.refresh_from_db()
            if not incident.acked_at:
                self.ack(incident)
            self.at(minutes)
            incident.refresh_from_db()
            self.assertEqual(incident.milestone, milestone, minutes)
        self.assertEqual(incident.alerts.count(), 3)
        self.assertEqual(self.kinds().count("palier d'excursion"), 3)
        self.assertIn("RÉACTIFS COMPROMIS", incident.alerts.get(level=1).message)

    def test_every_account_of_a_level_is_notified_and_inactive_ones_are_skipped(self):
        extra = User.objects.create_user("operateur1b", password="x")
        Duty.objects.create(user=extra, level=1)
        self.assertEqual(ingest(10, 50).incident.alerts.count(), 2)
        ingest(5, 50)
        User.objects.filter(username__startswith="operateur1").update(is_active=False)
        incident = ingest(10, 50).incident                          # plus personne au niveau 1 : on passe au 2
        self.assertEqual(list(incident.alerts.values_list("recipient", flat=True)), ["operateur2"])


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
        self.assertEqual(send(body).status_code, 201)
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
