from getpass import getpass
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from DHT.models import Duty, NotificationRoute
from DHT.notifications import telegram


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("mode", choices=["tp", "incident", "off", "chats"])

    def handle(self, mode, **options):
        if mode == "chats":
            token = getpass("Token BotFather (masqué) : ").strip()
            try:
                updates = telegram(token, "getUpdates")
            except (ValueError, OSError) as error:
                raise CommandError(f"Lecture impossible ({type(error).__name__}). Vérifier token, réseau et webhook.") from None
            chats = {m["chat"]["id"]: m["chat"] for u in updates if (m := u.get("message"))}
            for chat_id, chat in chats.items():
                self.stdout.write(f"{chat_id}  {chat.get('title') or chat.get('first_name', '')}")
            if not chats:
                self.stdout.write("Envoyer /start au bot dans Telegram, puis recommencer.")
            return
        routes = []
        levels = {"tp": [1], "incident": [1, 2, 3], "off": []}[mode]
        duties = Duty.objects.select_related("user").filter(level__in=levels, user__is_active=True).order_by("level", "pk")
        if levels and not duties:
            raise CommandError("Exécuter manage.py setup_monitor.")
        for duty in duties:
            self.stdout.write(f"Niveau {duty.level} : {duty.user.username}")
            email = input("Adresse e-mail destinataire : ").strip()
            try:
                validate_email(email)
                chat = int(input("Chat ID Telegram du destinataire : ").strip())
                if chat == 0:
                    raise ValueError
            except (ValueError, ValidationError):
                raise CommandError("Adresse e-mail ou chat ID invalide.") from None
            routes.append(NotificationRoute(duty=duty, mode=mode, email=email, chat_id=chat))
        with transaction.atomic():
            NotificationRoute.objects.all().delete()
            NotificationRoute.objects.bulk_create(routes)
        self.stdout.write(f"Mode enregistré : {mode}. Applicable aux nouveaux événements.")
