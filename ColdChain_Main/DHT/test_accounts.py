import json
import re
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib import import_module
from io import StringIO

from django.apps import apps
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from .models import Duty, EventLog

OLD, NEW = "Frigo-Labo-2026", "Nouveau-Frigo-77"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())
        cls.sara = User.objects.get(username="operateur1")
        cls.sara.email = "sara@example.com"
        cls.sara.set_password(OLD)
        cls.sara.save()

    def setUp(self):
        cache.clear()

    def sign_in(self, email="sara@example.com", password=OLD):
        return APIClient().post("/api/auth/token/", {"email": email, "password": password}, format="json")

    def phone(self, access):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + access)
        return client


class SignIn(Base):
    def test_phone_signs_in_by_email_whatever_the_case(self):
        for name in ("sara@example.com", "SARA@Example.com", "operateur1"):   # l'identifiant reste accepté
            answer = self.sign_in(name)
            self.assertEqual((answer.status_code, answer.json()["role"]), (200, "Opérateur 1"), name)
        self.assertEqual(self.phone(answer.json()["access"]).get("/api/state/").status_code, 200)

    def test_refusals_never_say_which_part_is_wrong(self):
        User.objects.create_user("visiteur", email="v@example.com", password=OLD)          # aucun rôle
        User.objects.filter(username="operateur2").update(email="k@example.com", is_active=False)
        answers = [self.sign_in(*pair) for pair in (("sara@example.com", "faux"), ("inconnu@example.com", OLD),
                                                    ("v@example.com", OLD), ("k@example.com", OLD), ("", ""))]
        self.assertEqual({a.status_code for a in answers}, {400})
        self.assertEqual(len({a.json()["detail"] for a in answers}), 1)

    def test_web_page_accepts_the_email(self):
        self.assertContains(self.client.get("/login/"), "Mot de passe oublié")
        self.assertRedirects(self.client.post("/login/", {"username": "sara@example.com", "password": OLD}), "/")

    def test_repeated_attempts_are_slowed_down(self):
        codes = [self.sign_in(password="faux").status_code for _ in range(22)]
        self.assertEqual((codes[0], codes[-1]), (400, 429))
        page = self.client.post("/login/", {"username": "sara@example.com", "password": OLD})
        self.assertContains(page, "Trop d’essais", status_code=429)


class Tokens(Base):
    def test_refresh_gives_a_new_access_and_survives_a_lost_answer(self):
        first = self.sign_in().json()["refresh"]
        for _ in range(2):   # réponse perdue en route : le même jeton peut resservir
            renewed = APIClient().post("/api/auth/refresh/", {"refresh": first}, format="json")
            self.assertEqual(renewed.status_code, 200)
        self.assertNotEqual(renewed.json()["refresh"], first)
        self.assertEqual(self.phone(renewed.json()["access"]).get("/api/state/").status_code, 200)

    def test_expired_forged_or_missing_access_is_refused(self):
        expired = AccessToken.for_user(self.sara)
        expired.set_exp(lifetime=-timedelta(minutes=1))
        for token in (str(expired), "faux", self.sign_in().json()["refresh"]):
            self.assertEqual(self.phone(token).get("/api/state/").status_code, 401)
        self.assertEqual(APIClient().get("/api/state/").status_code, 401)

    def test_logout_cancels_the_refresh_token(self):
        refresh = self.sign_in().json()["refresh"]
        self.assertEqual(APIClient().post("/api/auth/logout/", {"refresh": refresh}, format="json").status_code, 200)
        self.assertEqual(APIClient().post("/api/auth/refresh/", {"refresh": refresh}, format="json").status_code, 401)

    def test_disabled_account_is_out_at_once(self):
        tokens = self.sign_in().json()
        User.objects.filter(pk=self.sara.pk).update(is_active=False)
        self.assertEqual(self.phone(tokens["access"]).get("/api/state/").status_code, 401)
        self.assertEqual(APIClient().post("/api/auth/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code, 401)


class Forgotten(Base):
    def link(self):
        return re.search(r"https?://\S+(/nouveau-mot-de-passe/\S+)", mail.outbox[-1].body).group(1)

    def test_whole_path_from_the_site(self):
        tokens = self.sign_in().json()
        self.assertContains(self.client.post("/mot-de-passe-oublie/", {"email": "sara@example.com"}), "Si un compte utilise")
        self.assertEqual(mail.outbox[0].to, ["sara@example.com"])
        link = self.link()
        form = self.client.get(link, follow=True)
        self.assertContains(form, "Nouveau mot de passe")
        weak = self.client.post(form.request["PATH_INFO"], {"new_password1": "123", "new_password2": "123"})
        self.assertEqual(weak.status_code, 200)
        done = self.client.post(form.request["PATH_INFO"], {"new_password1": NEW, "new_password2": NEW})
        self.assertRedirects(done, "/login/?modifie=1")
        self.assertEqual((self.sign_in(password=OLD).status_code, self.sign_in(password=NEW).status_code), (400, 200))
        self.assertContains(self.client.get(link, follow=True), "plus valable")              # un lien ne sert qu'une fois
        self.assertEqual(self.phone(tokens["access"]).get("/api/state/").status_code, 401)   # anciens appareils déconnectés
        self.assertTrue(EventLog.objects.filter(kind="mot de passe réinitialisé", actor="operateur1").exists())

    def test_phone_request_and_unknown_address_look_the_same(self):
        ask = lambda email: APIClient().post("/api/auth/forgot/", {"email": email}, format="json")
        known, unknown = ask("sara@example.com"), ask("inconnu@example.com")
        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(self.client.get(self.link(), follow=True).context["validlink"])
        self.assertEqual(ask("pas une adresse").status_code, 400)

    def test_requests_are_limited(self):
        for _ in range(10):
            self.client.post("/mot-de-passe-oublie/", {"email": "sara@example.com"})
        self.assertEqual(self.client.post("/mot-de-passe-oublie/", {"email": "sara@example.com"}).status_code, 429)
        self.assertEqual(APIClient().post("/api/auth/forgot/", {"email": "sara@example.com"}).status_code, 429)
        self.assertEqual(len(mail.outbox), 10)


class BrevoMail(Base):
    def test_reset_link_goes_through_the_https_api(self):
        received = []

        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append((self.headers["api-key"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                refused = self.headers["api-key"] != "cle"
                self.send_response(401 if refused else 201)
                self.end_headers()
                self.wfile.write(b'{"message":"Key not found"}' if refused else b"{}")

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        brevo = {"EMAIL_BACKEND": "DHT.brevo.BrevoBackend", "BREVO_URL": f"http://127.0.0.1:{server.server_port}/",
                 "DEFAULT_FROM_EMAIL": "labo@example.com"}
        with self.settings(**brevo, BREVO_API_KEY="cle"):
            self.client.post("/mot-de-passe-oublie/", {"email": "sara@example.com"})
            self.assertEqual(mail.send_mail("Objet", "Texte", None, ["a@example.com"]), 1)
        key, body = received[0]
        self.assertEqual((key, body["sender"]["email"], body["to"]), ("cle", "labo@example.com", [{"email": "sara@example.com"}]))
        self.assertIn("/nouveau-mot-de-passe/", body["textContent"])
        with self.settings(**brevo, BREVO_API_KEY="fausse"), self.assertRaisesMessage(ValueError, "Brevo 401 : "):
            mail.send_mail("Objet", "Texte", None, ["a@example.com"])


class Profile(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.sara)

    def send(self, method, url, data):
        return getattr(self.client, method)(url, data, content_type="application/json")

    def test_reading_and_editing_my_own_details(self):
        self.assertEqual(self.client.get("/api/profile/").json()["role_label"], "Opérateur 1")
        done = self.send("patch", "/api/profile/", {"phone": "+212 600 111 222"})
        self.assertEqual((done.status_code, done.json()["phone"]), (200, "+212 600 111 222"))
        self.assertEqual(self.send("patch", "/api/profile/", {"phone": "abc"}).status_code, 400)
        self.assertIn(APIClient().get("/api/profile/").status_code, (401, 403))

    def test_role_and_username_stay_out_of_reach(self):
        self.send("patch", "/api/profile/", {"role": 4, "username": "chef", "active": False, "password": NEW, "phone": "+212 600 111 222"})
        self.sara.refresh_from_db()
        self.assertEqual((self.sara.username, self.sara.duty.level, self.sara.is_active, self.sara.is_superuser),
                         ("operateur1", 1, True, False))
        self.assertTrue(self.sara.check_password(OLD))

    def test_changing_the_email_needs_the_password(self):
        change = lambda **extra: self.send("patch", "/api/profile/", {"email": "s.alami@example.com", **extra})
        self.assertEqual((change().status_code, change(current_password="faux").status_code), (400, 400))
        self.assertEqual(change(current_password=OLD).status_code, 200)
        self.assertEqual(self.sign_in("s.alami@example.com").status_code, 200)
        User.objects.filter(username="operateur2").update(email="k@example.com")
        self.assertEqual(self.send("patch", "/api/profile/", {"email": "K@example.com", "current_password": OLD}).status_code, 400)

    def test_password_change_keeps_this_session_and_ends_the_others(self):
        tokens = self.sign_in().json()
        url = "/api/profile/password/"
        self.assertEqual(self.send("post", url, {"current_password": "faux", "password": NEW}).status_code, 400)
        self.assertIn("password", self.send("post", url, {"current_password": OLD, "password": "123"}).json())
        self.assertEqual(self.send("post", url, {"current_password": OLD, "password": NEW}).status_code, 200)
        self.assertEqual(self.client.get("/api/profile/").status_code, 200)
        self.assertEqual(self.phone(tokens["access"]).get("/api/profile/").status_code, 401)

    def test_password_change_from_the_phone_returns_working_tokens(self):
        phone = self.phone(self.sign_in().json()["access"])
        fresh = phone.post("/api/profile/password/", {"current_password": OLD, "password": NEW}, format="json").json()
        self.assertEqual(phone.get("/api/profile/").status_code, 401)
        self.assertEqual(self.phone(fresh["access"]).get("/api/profile/").status_code, 200)
        self.assertEqual(APIClient().post("/api/auth/refresh/", {"refresh": fresh["refresh"]}, format="json").status_code, 200)


class MigrationOfOldAccounts(TestCase):
    def test_admin_moves_up_and_places_are_given_in_order(self):
        for name, level in (("chef", 3), ("a", 1), ("b", 2), ("c", 1), ("d", 2)):
            Duty.objects.create(user=User.objects.create_user(name), level=level)
        import_module("DHT.migrations.0009_trois_operateurs").three_operators(apps, None)
        self.assertEqual({d.user.username: (d.level, d.user.is_active) for d in Duty.objects.select_related("user")},
                         {"chef": (4, True), "a": (1, True), "b": (2, True), "c": (3, True), "d": (2, False)})
