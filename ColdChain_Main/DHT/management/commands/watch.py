import time
from django.core.management.base import BaseCommand
from DHT.services import run_cycle


class Command(BaseCommand):
    help = "Surveille le nœud (hors ligne), les rappels et l'escalade, et envoie les notifications en attente."

    def handle(self, **options):
        self.stdout.write("Surveillance active • contrôle toutes les 5 secondes. Ctrl+C pour arrêter.")
        while True:
            sent = run_cycle()
            if sent:
                self.stdout.write(f"{sent} notification(s) traitée(s).")
            time.sleep(5)
