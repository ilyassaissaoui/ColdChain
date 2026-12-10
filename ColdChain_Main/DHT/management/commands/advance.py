from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from DHT.models import Settings
from DHT.services import clock


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("minutes", type=int)

    @transaction.atomic
    def handle(self, minutes, **options):
        if not settings.DEMO or minutes <= 0:
            raise CommandError("Réservé à COLD_DEMO=1 et à une durée positive.")
        config = Settings.objects.get(pk=1)
        config.offset_minutes += minutes
        config.save(update_fields=["offset_minutes"])
        self.stdout.write(clock(config).isoformat())
