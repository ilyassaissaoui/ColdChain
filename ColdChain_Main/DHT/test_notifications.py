from io import StringIO
from unittest.mock import patch
from django.core.management import call_command
from django.test import TestCase, override_settings
from .models import Delivery, Duty, NotificationRoute, Settings
from .services import ingest, tick
from .notifications import claim, dispatch


class ExternalAlertsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_monitor", stdout=StringIO())

    def route(self, level, mode):
        NotificationRoute.objects.create(duty=Duty.objects.get(level=level), mode=mode,
                                         email=f"op{level}@example.com", chat_id=level)

    @override_settings(TELEGRAM_TOKEN="fake")
    def test_tp_and_independent_channels(self):
        self.route(1, "tp")
        ingest(20, 50)
        ingest(25, 50)
        self.assertEqual(Delivery.objects.count(), 0)
        sample = ingest(30, 52)
        ingest(26.3, 51)
        self.assertEqual(Delivery.objects.count(), 4)
        email = claim()
        with patch("DHT.notifications.EmailMessage.send", side_effect=OSError("smtp failure")):
            dispatch(email)
        self.assertEqual(email.status, "à vérifier")
        message = claim()
        with patch("DHT.notifications.telegram") as send:
            dispatch(message)
            send.assert_called_once_with("fake", "sendMessage", chat_id="1", text=message.message)
        self.assertEqual(message.status, "accepté")
        self.assertIn(f"#{sample.pk}", message.message)
        call_command("send_alerts", retry=email.pk, stdout=StringIO())
        with patch("DHT.notifications.EmailMessage.send", return_value=1):
            dispatch(claim())
        email.refresh_from_db()
        self.assertEqual(email.status, "accepté")

    @override_settings(DEMO=True)
    def test_escalation(self):
        for level in (1,2,3):
            self.route(level, "incident")
        ingest(10,55)
        ingest(30,55)
        self.assertEqual(Delivery.objects.count(),2)      # une 2e mesure hors plage ne crée pas de rappel de plus
        Settings.objects.filter(pk=1).update(offset_minutes=165)
        tick()
        tick()
        self.assertEqual(Delivery.objects.count(),8)      # 1er rappel : niveau 1 ; 9e rappel : niveaux 1, 2 et 3
        self.assertEqual(list(Delivery.objects.filter(channel="Telegram").order_by("pk").values_list("address",flat=True)),
                         ["1","1","2","3"])

    @override_settings(EMAIL_HOST_USER="sender@example.com")
    def test_account_email_is_used_without_any_route(self):
        Duty.objects.get(level=1).user.__class__.objects.filter(username="operateur1").update(email="n1@example.com")
        ingest(10, 50)
        self.assertEqual(list(Delivery.objects.values_list("channel", "address")), [("Gmail", "n1@example.com")])

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                       EMAIL_HOST_USER="sender@example.com", EMAIL_HOST_PASSWORD="example",
                       ALERT_EMAIL_TO="recipient@example.com", TELEGRAM_TOKEN="", TELEGRAM_CHAT_ID="")
    def test_gmail_from_settings_without_worker(self):
        from django.core import mail
        with self.captureOnCommitCallbacks(execute=True):
            ingest(25, 50)
            sample = ingest(26.3, 51)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["recipient@example.com"])
        self.assertIn(f"#{sample.pk}", mail.outbox[0].body)
        self.assertEqual(Delivery.objects.get().status, "accepté")
