import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Action, Alert, ChatMessage, Delivery, Device, EventLog, Incident, Settings
from .notifications import reception
from .services import ingest, run_cycle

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

    def later(self, minutes):
        Settings.objects.filter(pk=1).update(offset_minutes=minutes)
        run_cycle()

    def test_reminders_repeat_every_20_minutes_until_acknowledged(self):
        alert = ingest(10, 50).incident.alerts.get(level=1)
        self.later(19)
        self.assertEqual(len(self.expo.received), 1)
        self.later(20)
        self.assertEqual(len(self.expo.received), 2)
        self.assertEqual(self.expo.received[1]["data"]["attempt"], 2)
        self.api(self.op1).post(f"/api/alarms/{alert.pk}/ack/")
        self.later(60)
        self.assertEqual(len(self.expo.received), 2)                       # acquittée : plus de rappel
        self.assertEqual(Alert.objects.get(pk=alert.pk).pushes, 2)

    def test_reminders_stop_when_temperature_is_back_to_normal(self):
        ingest(10, 50)
        run_cycle()
        ingest(5, 50)
        self.later(50)
        self.assertEqual(len(self.expo.received), 1)

    def test_one_acknowledgement_silences_every_phone(self):
        Device.objects.create(user=self.op2, token=TOKEN2)
        incident = ingest(10, 50).incident
        self.later(80)
        self.assertEqual(len(self.api(self.op2).get("/api/state/").json()["alarms"]), 1)
        self.api(self.op1).post(f"/api/alarms/{incident.alerts.get(level=1).pk}/ack/")
        self.assertEqual(self.api(self.op2).get("/api/state/").json()["alarms"], [])

    def test_escalation_pushes_the_next_operator_only_if_they_have_a_phone(self):
        Device.objects.create(user=self.op2, token=TOKEN2)
        incident = ingest(10, 50).incident
        Settings.objects.filter(pk=1).update(offset_minutes=81)
        run_cycle()
        recipients = sorted(m["to"] for m in self.expo.received)
        self.assertEqual(recipients, [TOKEN1, TOKEN1, TOKEN2])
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
    def test_conversation_exists_only_during_an_incident(self):
        one = self.api(self.op1)
        self.assertEqual(one.get("/api/chat/").json(), {"incident": None, "open": False, "messages": []})
        self.assertEqual(one.post("/api/chat/", {"text": "Bonjour"}).status_code, 409)
        first = ingest(10, 50).incident
        self.assertEqual(one.post("/api/chat/", {"text": "Je regarde", "incident": first.pk}).status_code, 201)
        ingest(5, 50)
        self.assertEqual(one.post("/api/chat/", {"text": "Trop tard"}).status_code, 409)
        old = one.get(f"/api/chat/?incident={first.pk}").json()
        self.assertEqual((old["open"], [m["text"] for m in old["messages"]]), (False, ["Je regarde"]))
        second = ingest(10, 50).incident
        self.assertEqual(one.get("/api/chat/").json(), {"incident": second.pk, "open": True, "messages": []})
        self.assertEqual(one.post("/api/chat/", {"text": "x", "incident": first.pk}).status_code, 409)
        self.assertEqual(one.get("/api/chat/?incident=abc").status_code, 400)

    def test_open_conversation_between_members(self):
        ingest(10, 50)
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
        ingest(10, 50)
        self.assertEqual(self.api(self.op1).post("/api/chat/", {"text": "   "}).status_code, 400)
        self.assertEqual(self.api(self.op1).post("/api/chat/", {"text": "x" * 1001}).status_code, 400)
        self.assertEqual(APIClient().get("/api/chat/").status_code, 401)
        outsider = User.objects.create_user("visiteur", password="Visiteur-12345")
        self.assertEqual(self.api(outsider).get("/api/chat/").status_code, 403)
        self.assertEqual(self.api(self.admin).post("/api/chat/", {"text": "Point de situation à 8 h."}).status_code, 201)

    def test_dashboard_session_can_chat_too(self):
        ingest(10, 50)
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


@patch("DHT.notifications.expo_push", side_effect=lambda messages: [{"status": "ok"}] * len(messages))
class RingingPhoneTests(TestCase):
    """Téléphone avec sonnerie native : message « données », accusé signé, état visible par l'équipe."""

    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())
        cls.op1 = User.objects.get(username="operateur1")

    def open_incident(self):
        Device.objects.create(user=self.op1, token=TOKEN1, platform="android", rings=True)
        with self.captureOnCommitCallbacks(execute=True):
            return ingest(10, 50).incident

    def phone(self, receipt, event):
        return APIClient().post("/api/alarms/receipt/", {"receipt": receipt, "event": event}, format="json")

    def test_the_message_wakes_the_application_instead_of_the_tray(self, push):
        incident = self.open_incident()
        sent = push.call_args.args[0][0]
        self.assertFalse({"title", "body", "channelId"} & set(sent))
        self.assertFalse({"title", "message"} & set(sent["data"]))      # sinon Expo afficherait une notification
        self.assertEqual((sent["priority"], sent["ttl"]), ("high", 24 * 3600))
        self.assertEqual((sent["data"]["kind"], sent["data"]["round"]), ("alarm", incident.notifications))

    def test_ticks_go_from_sent_to_received_to_seen_to_acked(self, push):
        incident = self.open_incident()
        token = push.call_args.args[0][0]["data"]["receipt"]
        state = lambda: reception(Incident.objects.get(pk=incident.pk))[0]["state"]
        self.assertEqual(state(), "sent")
        self.assertEqual(self.phone(token, "check").json(), {"active": True})
        self.assertEqual(state(), "sent")                               # vérifier n'est pas recevoir
        self.assertEqual(self.phone(token, "ring").json(), {"active": True})
        self.assertEqual(state(), "received")
        self.phone(token, "seen")
        self.assertEqual(state(), "seen")
        self.assertEqual(EventLog.objects.filter(kind="alerte reçue").count(), 1)
        ingest(5, 50)
        self.assertEqual(self.phone(token, "ring").json(), {"active": False})   # reçu trop tard : ne plus sonner

    def test_seen_implies_received(self, push):
        incident = self.open_incident()
        self.phone(push.call_args.args[0][0]["data"]["receipt"], "seen")
        self.assertIsNotNone(incident.alerts.get().rang_at)

    def test_a_forged_receipt_changes_nothing(self, push):
        incident = self.open_incident()
        for token in ("", "1", "faux:signature", None):
            self.assertEqual(self.phone(token, "ring").status_code, 400)
        good = push.call_args.args[0][0]["data"]["receipt"]
        self.assertEqual(self.phone(good, "ack").status_code, 400)       # l'accusé ne permet pas d'acquitter
        self.assertIsNone(incident.alerts.get().rang_at)

    def test_refused_or_missing_phone_is_visible(self, push):
        push.side_effect = lambda messages: [{"status": "error", "message": "refus"}]
        self.assertEqual(reception(self.open_incident())[0]["state"], "failed")
        Device.objects.all().delete()
        ingest(5, 50)
        self.assertEqual(reception(ingest(10, 50).incident)[0]["state"], "none")

    def test_the_team_sees_it_on_phone_and_site(self, push):
        incident = self.open_incident()
        phone = APIClient(); phone.force_authenticate(User.objects.get(username="operateur2"))
        self.assertEqual(phone.get("/api/state/").json()["reception"][0]["recipient"], "operateur1")
        self.client.force_login(User.objects.get(username="operateur2"))
        self.assertEqual(self.client.get(f"/api/incidents/{incident.pk}/").json()["reception"][0]["state"], "sent")

    def test_registering_keeps_the_ringing_capability(self, push):
        phone = APIClient(); phone.force_authenticate(self.op1)
        phone.post("/api/devices/", {"token": TOKEN1, "platform": "android", "rings": True}, format="json")
        self.assertTrue(Device.objects.get().rings)

    def test_conversations_of_past_incidents_stay_readable(self, push):
        phone = APIClient(); phone.force_authenticate(self.op1)
        self.assertEqual(phone.get("/api/conversations/").json(), [])
        first = ingest(10, 50).incident
        phone.post("/api/chat/", {"text": "Je regarde"}, format="json")
        ingest(5, 50)
        ingest(10, 50); ingest(5, 50)                                     # sans message : pas dans la liste
        now = ingest(10, 50).incident
        rows = phone.get("/api/conversations/").json()
        self.assertEqual([(r["incident"], r["open"], r["count"]) for r in rows], [(now.pk, True, 0), (first.pk, False, 1)])
        self.assertEqual(rows[1]["last"]["text"], "Je regarde")
        self.assertIn(APIClient().get("/api/conversations/").status_code, (401, 403))
