import secrets
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from DHT.models import Settings, Duty


class Command(BaseCommand):
    @transaction.atomic
    def handle(self, **options):
        Settings.objects.get_or_create(pk=1)
        for level, name in enumerate(["admin", "operateur1", "operateur2", "operateur3"]):
            user, created = User.objects.get_or_create(username=name)
            if created:
                password = secrets.token_urlsafe(12)
                user.set_password(password)
                user.is_staff = user.is_superuser = level == 0
                user.save()
                self.stdout.write(f"{name}  {password}")
            if level:
                Duty.objects.get_or_create(level=level, defaults={"user": user})
