import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Action, Alert, ChatMessage, Delivery, Device, Duty
from .services import ingest, remind, run_cycle

TOKEN1 = "ExponentPushToken[aaaaaaaaaaaaaaaaaaaaaa]"
TOKEN2 = "ExponentPushToken[bbbbbbbbbbbbbbbbbbbbbb]"


class FakeExpo:
    """Vrai serveur HTTP local qui imite https://exp.host/--/api/v2/push/send."""

    def __init__(self):
        self.received = []
        self.reply = None   # fonction(messages) -> tickets ; par défaut tout est « ok »
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                messages = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.received.extend(messages)
                tickets = outer.reply(messages) if outer.reply else [{"status": "ok", "id": "t"} for _ in messages]
                body = json.dumps({"data": tickets}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/--/api/v2/push/send"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())
        cls.op1, cls.op2 = User.objects.get(username="operateur1"), User.objects.get(username="operateur2")
        cls.admin = User.objects.get(username="admin")

    def setUp(self):
        cache.clear()
        self.expo = FakeExpo()
        self.addCleanup(self.expo.stop)
        override = override_settings(EXPO_PUSH_URL=self.expo.url, DEBUG=True, DEMO=True)
        override.enable()
        self.addCleanup(override.disable)

    def api(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.get_or_create(user=user)[0].key)
        return client


class LoginAndDevices(Base):
    def test_login_rules(self):
        client = APIClient()
        self.assertEqual(client.post("/api/auth/token/", {"username": "operateur1", "password": "faux"}).status_code, 400)
        outsider = User.objects.create_user("visiteur", password="Visiteur-12345")
        self.assertEqual(client.post("/api/auth/token/", {"username": "visiteur", "password": "Visiteur-12345"}).status_code, 400)
        self.op1.set_password("Mot-de-passe-test-1")
        self.op1.save()
        response = client.post("/api/auth/token/", {"username": "operateur1", "password": "Mot-de-passe-test-1"})
        self.assertEqual((response.status_code, response.json()["level"]), (200, 1))
        self.assertTrue(Token.objects.filter(key=response.json()["token"], user=self.op1).exists())

    def test_login_is_rate_limited(self):
        client = APIClient()
        codes = [client.post("/api/auth/token/", {"username": "x", "password": "y"}).status_code for _ in range(25)]
        self.assertEqual(codes[0], 400)
        self.assertIn(429, codes)

    def test_device_registration(self):
        client = self.api(self.op1)
        self.assertEqual(client.post("/api/devices/", {"token": "n-importe-quoi"}).status_code, 400)
        self.assertEqual(client.post("/api/devices/", {"token": TOKEN1, "platform": "android"}).status_code, 200)
        self.api(self.op2).post("/api/devices/", {"token": TOKEN1})        # même téléphone, autre compte
        self.assertEqual(Device.objects.get(token=TOKEN1).user, self.op2)
        self.api(self.op2).delete("/api/devices/", {"token": TOKEN1})
        self.assertFalse(Device.objects.exists())
        self.assertEqual(APIClient().post("/api/devices/", {"token": TOKEN1}).status_code, 401)


class TestAlarm(Base):
    def test_user_can_test_their_own_phone_without_any_incident(self):
        phone = self.api(self.op1)
        self.assertEqual(phone.post("/api/devices/test/").status_code, 409)        # aucun téléphone
        Device.objects.create(user=self.op1, token=TOKEN1)
        Device.objects.create(user=self.op2, token=TOKEN2)
        response = phone.post("/api/devices/test/")
        self.assertEqual((response.status_code, response.json()["results"][0]["status"]), (200, "accepté"))
        self.assertEqual([(m["to"], m["data"]["kind"], m["channelId"]) for m in self.expo.received],
                         [(TOKEN1, "test", "coldchain-alarm")])                    # uniquement SON téléphone
        self.assertFalse(Alert.objects.exists())


class AlarmFlow(Base):
    def setUp(self):
        super().setUp()
        Device.objects.create(user=self.op1, token=TOKEN1, platform="android")

    def test_incident_pushes_phone_with_alarm_channel_then_tracks_everything(self):
        incident = ingest(10, 50).incident
        alert = incident.alerts.get(level=1)
        self.assertEqual(Delivery.objects.get(channel="Push").status, "en attente")
        run_cycle()
        sent = self.expo.received[0]
        self.assertEqual((sent["to"], sent["channelId"], sent["priority"]), (TOKEN1, "coldchain-alarm", "high"))
        self.assertEqual((sent["data"]["alert_id"], sent["data"]["incident_id"]), (alert.pk, incident.pk))
        self.assertEqual(Delivery.objects.get(channel="Push").status, "accepté")

        phone = self.api(self.op1)
        ring = phone.post(f"/api/alarms/{alert.pk}/ring/").json()
        again = phone.post(f"/api/alarms/{alert.pk}/ring/").json()
        self.assertIsNotNone(ring["rang_at"])
        self.assertEqual(ring["rang_at"], again["rang_at"])       # le premier événement fait foi
        self.assertIsNone(ring["seen_at"])
        self.assertEqual(len(phone.get("/api/state/").json()["alarms"]), 1)

        self.assertIsNotNone(phone.post(f"/api/alarms/{alert.pk}/seen/").json()["seen_at"])
        done = phone.post(f"/api/alarms/{alert.pk}/ack/", {"note": "Porte restée ouverte, refermée."}).json()
        self.assertIsNotNone(done["acked_at"])
        self.assertEqual(done["ack_note"], "Porte restée ouverte, refermée.")
        self.assertEqual(phone.get("/api/state/").json()["alarms"], [])
        journal = Action.objects.get(incident=incident)
        self.assertIn("Porte restée ouverte", journal.message)
        self.assertFalse(journal.closed)
        self.assertFalse(incident.refresh_from_db() or incident.ended)   # acquitter ne clôture pas l'incident

    def test_only_the_recipient_or_admin_may_answer(self):
        alert = ingest(10, 50).incident.alerts.get(level=1)
        self.assertEqual(self.api(self.op2).post(f"/api/alarms/{alert.pk}/ack/").status_code, 403)
        self.assertEqual(APIClient().post(f"/api/alarms/{alert.pk}/ack/").status_code, 401)
        self.assertEqual(self.api(self.admin).post(f"/api/alarms/{alert.pk}/ring/").status_code, 200)
        self.assertEqual(self.api(self.op1).post(f"/api/alarms/{alert.pk}/inconnu/").status_code, 404)
        self.assertEqual(self.api(self.op1).post("/api/alarms/9999/ack/").status_code, 404)

    def test_reminders_repeat_until_acknowledged(self):
        alert = ingest(10, 50).incident.alerts.get(level=1)
        run_cycle()
        now = timezone.now()
        self.assertEqual(remind(now), 0)                                   # trop tôt : relance toutes les 2 min
        self.assertEqual(remind(now + timedelta(minutes=3)), 1)
        run_cycle()
        self.assertEqual(len(self.expo.received), 2)
        self.assertEqual(self.expo.received[1]["data"]["attempt"], 2)
        self.api(self.op1).post(f"/api/alarms/{alert.pk}/ack/")
        self.assertEqual(remind(now + timedelta(minutes=30)), 0)           # acquittée : plus de relance
        self.assertEqual(Alert.objects.get(pk=alert.pk).pushes, 2)

    def test_reminders_stop_when_incident_closed_or_cap_reached(self):
        incident = ingest(10, 50).incident
        run_cycle()
        with override_settings(ALARM_MAX_PUSHES=1):
            self.assertEqual(remind(timezone.now() + timedelta(hours=1)), 0)
        incident.ended = timezone.now()
        incident.save()
        self.assertEqual(remind(timezone.now() + timedelta(hours=1)), 0)

    def test_escalation_pushes_the_next_operator_only_if_they_have_a_phone(self):
        Device.objects.create(user=self.op2, token=TOKEN2)
        incident = ingest(10, 50).incident
        from .models import Settings
        Settings.objects.filter(pk=1).update(offset_minutes=61)
        run_cycle()
        recipients = sorted(m["to"] for m in self.expo.received)
        self.assertEqual(recipients, [TOKEN1, TOKEN2])
        self.assertEqual(incident.alerts.count(), 2)

    def test_dead_phone_is_forgotten_and_failure_is_audited(self):
        self.expo.reply = lambda messages: [{"status": "error", "message": "x",
                                             "details": {"error": "DeviceNotRegistered"}} for _ in messages]
        ingest(10, 50)
        run_cycle()
        delivery = Delivery.objects.get(channel="Push")
        self.assertEqual(delivery.status, "à vérifier")
        self.assertIn("DeviceNotRegistered", delivery.error)
        self.assertFalse(Device.objects.exists())

    def test_unreachable_push_service_never_breaks_ingestion(self):
        with override_settings(EXPO_PUSH_URL="http://127.0.0.1:9/push"):
            ingest(10, 50)
            run_cycle()
        self.assertEqual(Delivery.objects.get(channel="Push").status, "à vérifier")

    def test_journal_exposes_tracking_to_the_dashboard(self):
        alert = ingest(10, 50).incident.alerts.get(level=1)
        self.api(self.op1).post(f"/api/alarms/{alert.pk}/ring/")
        self.client.force_login(self.op1)
        row = self.client.get("/dashboard/").json()["incidents"][0]["alerts"][0]
        self.assertEqual(row["id"], alert.pk)
        self.assertIsNotNone(row["rang_at"])
        self.assertIsNone(row["acked_at"])


class TeamChat(Base):
    def test_open_conversation_between_members(self):
        Device.objects.create(user=self.op1, token=TOKEN1)
        Device.objects.create(user=self.op2, token=TOKEN2)
        one, two = self.api(self.op1), self.api(self.op2)
        self.assertEqual(one.get("/api/chat/").json()["messages"], [])
        sent = one.post("/api/chat/", {"text": "Je suis en route."})
        self.assertEqual((sent.status_code, sent.json()["level"]), (201, 1))
        seen = two.get("/api/chat/").json()["messages"]
        self.assertEqual([(m["author"], m["text"]) for m in seen], [("operateur1", "Je suis en route.")])
        two.post("/api/chat/", {"text": "Reçu, j'appelle le technicien."})
        after = one.get(f"/api/chat/?after={sent.json()['id']}").json()["messages"]
        self.assertEqual([m["author"] for m in after], ["operateur2"])
        self.assertEqual(ChatMessage.objects.count(), 2)
        # notification push uniquement vers les AUTRES membres
        run_cycle()
        chat_pushes = [m for m in self.expo.received if m["data"]["kind"] == "chat"]
        self.assertEqual([(m["to"], m["channelId"]) for m in chat_pushes[:1]], [(TOKEN2, "coldchain-chat")])
        self.assertEqual(sorted(m["to"] for m in chat_pushes), [TOKEN1, TOKEN2])

    def test_validation_and_access(self):
        self.assertEqual(self.api(self.op1).post("/api/chat/", {"text": "   "}).status_code, 400)
        self.assertEqual(self.api(self.op1).post("/api/chat/", {"text": "x" * 1001}).status_code, 400)
        self.assertEqual(APIClient().get("/api/chat/").status_code, 401)
        outsider = User.objects.create_user("visiteur", password="Visiteur-12345")
        self.assertEqual(self.api(outsider).get("/api/chat/").status_code, 403)
        self.assertEqual(self.api(self.admin).post("/api/chat/", {"text": "Point de situation à 8 h."}).status_code, 201)

    def test_dashboard_session_can_chat_too(self):
        self.client.force_login(self.op1)
        self.assertEqual(self.client.post("/api/chat/", {"text": "Depuis le web"}, content_type="application/json").status_code, 201)
        self.assertEqual(self.client.get("/api/chat/").json()["messages"][0]["text"], "Depuis le web")


class StateSummary(Base):
    def test_state_before_and_during_incident(self):
        phone = self.api(self.op1)
        self.assertEqual(phone.get("/api/state/").json()["latest"], None)
        ingest(5, 50)
        calm = phone.get("/api/state/").json()
        self.assertEqual((calm["latest"]["temperature"], calm["incident"], calm["alarms"]), (5.0, None, []))
        ingest(11, 50)
        hot = phone.get("/api/state/").json()
        self.assertEqual((hot["incident"]["peak"], hot["incident"]["destroyed"], len(hot["alarms"])), (11.0, False, 1))
