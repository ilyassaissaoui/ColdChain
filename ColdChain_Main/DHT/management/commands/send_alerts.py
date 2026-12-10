import time
from django.core.management.base import BaseCommand, CommandError
from DHT.notifications import claim, dispatch
from DHT.models import Delivery
from DHT.services import tick


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--retry", type=int, metavar="ID")

    def handle(self, **options):
        if options["retry"] is not None:
            updated = Delivery.objects.filter(pk=options["retry"], status__in=["à vérifier", "en cours"]).update(
                status="en attente", error="", finished=None)
            if not updated:
                raise CommandError("Aucun envoi récupérable avec cet ID.")
            self.stdout.write("Remis en attente.")
            return
        self.stdout.write("Surveillance et distribution actives. Ctrl+C pour arrêter.")
        while True:
            tick()
            delivery = claim()
            if delivery:
                dispatch(delivery)
                self.stdout.write(f"#{delivery.pk} {delivery.channel} {delivery.event} : {delivery.status} {delivery.error}")
            else:
                time.sleep(2)
