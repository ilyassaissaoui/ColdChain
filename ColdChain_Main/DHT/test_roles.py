from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings

from .models import Duty, EventLog, Settings
from .services import ingest

NEW = {"username": "sara", "email": "sara@example.com", "phone": "+212 600 000 000", "role": 1,
       "password": "Frigo-Labo-2026"}


@override_settings(DEMO=True)
class RolesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    def login(self, name):
        self.client.force_login(User.objects.get(username=name))

    def send(self, method, url, data):
        return getattr(self.client, method)(url, data, content_type="application/json")

    def test_role_is_mandatory(self):
        self.login("admin")
        for bad in ({k: v for k, v in NEW.items() if k != "role"}, {**NEW, "role": ""}, {**NEW, "role": 4}):
            response = self.send("post", "/api/users/", bad)
            self.assertEqual(response.status_code, 400)
            self.assertIn("role", response.json())
        self.assertFalse(User.objects.filter(username="sara").exists())
        self.assertEqual(self.send("post", "/api/users/", NEW).status_code, 201)
        user = User.objects.get(username="sara")
        self.assertEqual((user.duty.level, user.duty.phone, user.is_superuser), (1, NEW["phone"], False))
        self.assertTrue(user.check_password(NEW["password"]))
        self.assertEqual(self.send("patch", f"/api/users/{user.pk}/", {"role": None}).status_code, 400)

    def test_only_the_admin_manages_accounts_thresholds_and_journal(self):
        target = User.objects.get(username="operateur2").pk
        for name in ("operateur1", "operateur2"):
            self.login(name)
            self.assertEqual(self.send("post", "/api/users/", NEW).status_code, 403)
            self.assertEqual(self.send("patch", f"/api/users/{target}/", {"role": 3}).status_code, 403)
            self.assertEqual(self.send("patch", "/api/thresholds/", {"temp_max": 20}).status_code, 403)
            for url in ("/api/users/", "/api/thresholds/", "/api/events/"):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.assertIn(self.send("post", "/api/users/", NEW).status_code, (401, 403))
        self.assertFalse(User.objects.filter(username="sara").exists())

    def test_account_without_role_has_no_access(self):
        orphan = User.objects.create_user("orphelin", password="Orphelin-2026")
        page = self.client.post("/login/", {"username": "orphelin", "password": "Orphelin-2026"})
        self.assertContains(page, "pas de rôle")
        self.client.force_login(orphan)
        for url in ("/", "/dashboard/", "/export/csv/", "/api/state/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_command_line_superuser_is_an_administrator(self):
        self.assertEqual(User.objects.create_superuser("chef", password="x").duty.level, Duty.ADMIN)

    def test_django_admin_offers_no_way_around(self):
        self.login("admin")
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        for url in ("/admin/auth/user/add/", "/admin/DHT/settings/1/change/", "/admin/DHT/duty/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.get("/admin/DHT/eventlog/add/").status_code, 403)

    def test_last_admin_is_protected_and_deactivation_blocks_access(self):
        self.login("admin")
        me = User.objects.get(username="admin").pk
        self.assertEqual(self.send("patch", f"/api/users/{me}/", {"role": 1}).status_code, 409)
        self.assertEqual(self.send("patch", f"/api/users/{me}/", {"active": False}).status_code, 409)
        other = User.objects.get(username="operateur1")
        self.assertEqual(self.send("patch", f"/api/users/{other.pk}/", {"active": False}).status_code, 200)
        self.login("operateur1")
        self.assertEqual(self.client.get("/dashboard/").status_code, 302)

    def test_thresholds_are_applied_and_logged(self):
        self.login("admin")
        self.assertEqual(self.send("patch", "/api/thresholds/", {"temp_min": 9}).status_code, 400)
        self.assertEqual(self.send("patch", "/api/thresholds/", {"temp_max": 6}).status_code, 200)
        self.assertEqual(Settings.objects.get(pk=1).temp_max, 6)
        event = EventLog.objects.get(kind="seuils modifiés")
        self.assertEqual((event.actor, event.details), ("admin", {"changements": {"temp_max": [8.0, 6.0]}}))
        self.assertIsNotNone(ingest(7, 50).incident_id)

    def test_journal_is_append_only_and_complete(self):
        self.client.post("/login/", {"username": "admin", "password": "faux"})
        User.objects.get(username="operateur1")
        self.login("operateur1")
        incident = ingest(10, 50).incident
        self.assertEqual(self.client.post(f"/incidents/{incident.pk}/ack/", {"note": "J'y vais"}).status_code, 200)
        self.assertEqual(self.client.post(f"/incidents/{incident.pk}/ack/").status_code, 409)
        self.login("admin")
        kinds = {e["kind"] for e in self.client.get("/api/events/").json()["events"]}
        self.assertLessEqual({"connexion", "incident ouvert", "mesure hors plage", "alerte envoyée", "acquittement"}, kinds)
        event = EventLog.objects.first()
        for forbidden in (event.save, event.delete, EventLog.objects.all().delete,
                          lambda: EventLog.objects.update(actor="x")):
            self.assertRaises(TypeError, forbidden)
