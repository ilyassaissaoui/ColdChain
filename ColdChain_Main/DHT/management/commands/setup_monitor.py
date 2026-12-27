import secrets
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from DHT.models import Duty, Sensor, Settings

ACCOUNTS = [("admin", Duty.ADMIN), ("operateur1", 1), ("operateur2", 2), ("operateur3", 3)]


class Command(BaseCommand):
    help = "Crée les réglages et les comptes de départ, l'administrateur et les trois opérateurs."

    @transaction.atomic
    def handle(self, **options):
        Settings.objects.get_or_create(pk=1)
        Sensor.objects.get_or_create(pk=1)
        for name, level in ACCOUNTS:
            user = User.objects.filter(username=name).first()
            if not user:
                if level in Duty.OPERATORS and Duty.objects.filter(level=level, user__is_active=True).exists():
                    continue   # place déjà occupée par un autre compte
                password = secrets.token_urlsafe(12)
                create = User.objects.create_superuser if level == Duty.ADMIN else User.objects.create_user
                user = create(name, password=password)
                self.stdout.write(f"{name}  {password}")
            Duty.objects.get_or_create(user=user, defaults={"level": level})
