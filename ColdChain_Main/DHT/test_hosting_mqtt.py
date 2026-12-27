from io import StringIO
from unittest.mock import patch
from django.core.management import call_command
from django.test import TestCase, override_settings
from .models import Alert, Delivery, Dht11, Duty, NotificationRoute, Settings
from .mqtt import handle_message
from .services import ingest


class MqttMessageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    def test_valid_message_reaches_database_like_http(self):
        sample, text = handle_message(b'{"temperature": 5.5, "humidity": 52}')
        self.assertEqual((sample.temp, sample.hum), (5.5, 52))
        self.assertEqual(Dht11.objects.count(), 1)
        self.assertIn("aucun incident", text)

    def test_out_of_range_message_opens_an_incident(self):
        sample, text = handle_message(b'{"temperature": 12, "humidity": 50}')
        self.assertIsNotNone(sample.incident_id)
        self.assertEqual(sample.incident.alerts.count(), 1)

    def test_sensor_fault_message_is_recorded(self):
        sample, text = handle_message(b'{"device_id": "FRIGO-LAB-01", "temperature": null, "humidity": null, "sensor_ok": false}')
        self.assertEqual((sample.temp, sample.incident.kind), (None, "sensor"))
        self.assertIn("lecture invalide", text)

    def test_invalid_messages_are_rejected_and_never_stored(self):
        for payload in [b"not json", b"[1, 2]", b'{"temperature": 5}', b'{"temperature": "abc", "humidity": 40}',
                        b'{"temperature": 5, "humidity": 101}', b'{"temperature": NaN, "humidity": 40}',
                        b"\xff\xfe"]:
            sample, text = handle_message(payload)
            self.assertIsNone(sample, payload)
            self.assertTrue(text.startswith("refusé"), payload)
        self.assertEqual(Dht11.objects.count(), 0)


@override_settings(DEBUG=True, DEMO=True, TICK_KEY="secret-tick")
class TickEndpointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    def test_key_is_required(self):
        self.assertEqual(self.client.get("/api/tick/").status_code, 403)
        self.assertEqual(self.client.get("/api/tick/?key=wrong").status_code, 403)
        self.assertEqual(self.client.get("/api/tick/", HTTP_X_TICK_KEY="secret-tick").status_code, 200)
        self.assertEqual(self.client.post("/api/tick/?key=secret-tick").status_code, 200)

    @override_settings(TICK_KEY="")
    def test_disabled_when_no_key_configured(self):
        self.assertEqual(self.client.get("/api/tick/?key=").status_code, 403)

    def test_escalation_happens_without_dashboard_or_watch(self):
        incident = ingest(10, 50).incident
        self.assertEqual(incident.alerts.count(), 1)
        Settings.objects.filter(pk=1).update(offset_minutes=61)
        self.client.get("/api/tick/", HTTP_X_TICK_KEY="secret-tick")
        self.assertEqual(incident.alerts.count(), 2)
        Settings.objects.filter(pk=1).update(offset_minutes=121)
        self.client.get("/api/tick/", HTTP_X_TICK_KEY="secret-tick")
        self.client.get("/api/tick/", HTTP_X_TICK_KEY="secret-tick")
        self.assertEqual(list(incident.alerts.order_by("level").values_list("level", flat=True)), [1, 2, 3])

    def test_pending_deliveries_are_sent_by_the_endpoint(self):
        for level in (1, 2, 3):
            NotificationRoute.objects.create(duty=Duty.objects.get(level=level), mode="incident",
                                             email=f"op{level}@example.com", chat_id=level)
        ingest(10, 50)
        self.assertEqual(set(Delivery.objects.values_list("status", flat=True)), {"en attente"})

        def fake_dispatch(delivery):
            delivery.status = "accepté"
            delivery.save(update_fields=["status"])

        with patch("DHT.services.dispatch", side_effect=fake_dispatch) as sender:
            response = self.client.get("/api/tick/", HTTP_X_TICK_KEY="secret-tick")
        self.assertEqual(response.json()["deliveries_processed"], 2)
        self.assertEqual(sender.call_count, 2)
        self.assertEqual(set(Delivery.objects.values_list("status", flat=True)), {"accepté"})


class LocalNetworkAccess(TestCase):
    def test_phone_can_reach_the_pc_by_its_lan_address_in_demo_mode(self):
        self.assertEqual(self.client.get("/login/", HTTP_HOST="192.168.1.50:8000").status_code, 200)
