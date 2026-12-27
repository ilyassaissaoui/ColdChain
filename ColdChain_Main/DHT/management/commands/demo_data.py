"""Remplit la base de DÉMONSTRATION avec un mois d'activité fictive.

Les incidents sont rejoués par le vrai moteur (services.ingest / tick) avec des dates passées :
rappels, escalade, excursion et journal sont donc exactement ceux que le site aurait produits.
Aucun message n'est réellement envoyé.
"""
import math
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from DHT import services
from DHT.models import Action, Alert, ChatMessage, Delivery, Dht11, Duty, EventLog, Incident, Sensor, Settings

STEP = timedelta(minutes=20)
NODE = {"device_id": "FRIGO-LAB-01", "firmware": "1.2.0"}

# Les adresses example.com n'existent pas (domaine réservé aux exemples).
PEOPLE = [("admin", Duty.ADMIN), ("operateur1", 1), ("operateur2", 2), ("operateur3", 3)]
OLD_PEOPLE = ("y.idrissi", "l.tazi")   # comptes fictifs d'une version précédente de cette démonstration

# (jours avant aujourd'hui, heure, mesures, événements)
# mesures : une valeur toutes les 20 min, (température, humidité), "panne" ou None (nœud muet)
# événements : (minutes après le début, action, compte, texte)
STORY = [
    (27, 9, [(8.9, 58), (9.8, 61), (8.4, 57)], [
        (6, "seen", "operateur1", ""),
        (9, "chat", "operateur1", "La porte était mal fermée, je viens de la refermer."),
        (12, "chat", "operateur2", "Merci. Surveille la prochaine mesure."),
        (55, "note", "operateur1", "Porte refermée, joint nettoyé.")]),
    (23, 15, [(4.9, 84), (5.1, 86), (4.8, 83)], [
        (25, "seen", "operateur1", ""),
        (55, "note", "operateur1", "Condensation visible, bac de dégivrage vidé.")]),
    (19, 2, [None] * 6 + [(9.6, 62), (9.1, 60), (8.5, 58)], [
        (95, "chat", "operateur1", "Plus de mesures depuis 2 h, coupure de courant dans l'aile B ?"),
        (99, "chat", "operateur2", "Oui, confirmé par la sécurité. Je passe sur place."),
        (125, "seen", "operateur1", ""),
        (170, "note", "operateur2", "Coupure de courant de l'aile B. Frigo reparti normalement.")]),
    (16, 22, [(8.6 + min(i, 14) * .32, 60 + i % 5) for i in range(33)], [
        (170, "seen", "operateur3", ""),
        (172, "chat", "operateur3", "Je reçois l'alerte. Quelqu'un est sur place ?"),
        (400, "chat", "admin", "Personne ne répond, j'appelle le technicien d'astreinte."),
        (520, "chat", "operateur3", "Compresseur en panne, le technicien le remplace."),
        (640, "chat", "admin", "Plus de 10 h hors plage : les réactifs sont à jeter."),
        (655, "note", "admin", "Compresseur remplacé. Lot de réactifs détruit et recommandé.")]),
    (12, 11, ["panne", "panne"], [
        (15, "seen", "operateur1", ""),
        (35, "note", "operateur1", "Câble du capteur débranché, rebranché et fixé.")]),
    (8, 1, [(8.3 + min(i, 8) * .35, 57 + i % 4) for i in range(17)], [
        (95, "seen", "operateur2", ""),
        (130, "chat", "operateur2", "Dégivrage bloqué, je le relance à la main."),
        (240, "chat", "operateur1", "La température baisse ?"),
        (250, "chat", "operateur2", "Pas encore, je reste sur place."),
        (330, "note", "operateur2", "Cycle de dégivrage relancé, contrôle prévu demain.")]),
    (4, 14, [(1.6, 49), (1.2, 48)], [
        (10, "seen", "operateur1", ""),
        (35, "note", "operateur1", "Thermostat réglé trop bas, consigne remontée d'un cran.")]),
]
# Incident encore ouvert à la fin, depuis un peu plus d'une heure : opérateurs 1 et 2 alertés, opérateur 3 à venir.
CURRENT = [(8.7, 57), (9.3, 58), (9.6, 60), (9.8, 60)]
CURRENT_CHAT = [(24, "operateur1", "Alerte reçue, je vais voir le frigo."),
                (52, "operateur1", "La porte ferme bien, j'attends la prochaine mesure.")]


class Command(BaseCommand):
    help = "Données fictives réalistes sur 30 jours (mode démonstration uniquement)."

    def add_arguments(self, parser):
        parser.add_argument("--remplacer", action="store_true",
                            help="efface les mesures, incidents et journaux de démonstration existants (une copie est gardée)")
        parser.add_argument("--jours", type=int, default=30)

    def handle(self, remplacer, jours, **options):
        if not settings.DEMO:
            raise CommandError("Réservé à la démonstration : définir COLD_DEMO=1. La base réelle n'est jamais touchée.")
        if jours < 29:
            raise CommandError("Au moins 29 jours, pour contenir tous les incidents fictifs.")
        if not Settings.objects.filter(pk=1).exists():
            raise CommandError("Exécuter d'abord manage.py setup_monitor.")
        if Dht11.objects.exists():
            if not remplacer:
                raise CommandError("La base contient déjà des mesures. Ajouter --remplacer (une copie sera gardée).")
            self.backup()
        # Une seule transaction : le site ne voit jamais un état intermédiaire.
        with transaction.atomic(), patch.object(services, "queue_messages", self.fake_mail), \
                patch.object(services, "queue_push", self.fake_push):
            self.clear()
            self.people()
            self.replay(jours)
        self.stdout.write(f"{Dht11.objects.count()} mesures, {Incident.objects.count()} incidents, "
                          f"{ChatMessage.objects.count()} messages, {EventLog.objects.count()} événements.")
        self.stdout.write("Un incident est en cours. Pour le terminer : python scripts/simulate.py 5 52")

    def backup(self):
        source = Path(str(connection.settings_dict["NAME"]))
        if not source.is_file():
            return
        target = source.with_name(f"demo-sauvegarde-{datetime.now():%Y%m%d-%H%M%S}.sqlite3")
        connection.ensure_connection()
        copy = sqlite3.connect(target)
        try:
            connection.connection.backup(copy)
        finally:
            copy.close()
        self.stdout.write(f"Copie de la base précédente : {target.name}")

    def clear(self):
        for model in (Delivery, Alert, Action, ChatMessage, Dht11, Incident):
            model.objects.all().delete()
        # Le journal refuse tout effacement par l'application ; seule la démonstration repart de zéro.
        rows = EventLog.objects.all()
        rows._raw_delete(rows.db)
        Settings.objects.filter(pk=1).update(offset_minutes=0, temp_min=2, temp_max=8, hum_min=30, hum_max=80)
        Sensor.objects.update_or_create(pk=1, defaults={**NODE, "last_seen": None, "offline": False, "sensor_ok": True})

    def people(self):
        for user in User.objects.filter(username__in=OLD_PEOPLE, email__endswith="@example.com"):
            Duty.objects.filter(user=user).delete()
            user.delete()
        for i, (username, level) in enumerate(PEOPLE):
            user, created = User.objects.get_or_create(username=username)
            if created:   # l'administrateur choisira un mot de passe dans la page Comptes
                user.set_unusable_password()
            user.first_name = user.last_name = ""
            user.email = user.email or f"{username}@example.com"
            user.save()
            duty = Duty.objects.filter(user=user).first() or Duty(user=user)
            duty.level = level
            duty.phone = duty.phone or f"+212 500 00 00 {i + 1:02d}"
            duty.save()

    # --- Envois simulés : enregistrés comme acceptés, jamais transmis ---------
    def fake_mail(self, mode, duty, event, incident, message):
        if mode == "incident":
            self.delivery(event, "Gmail", duty.user.username, duty.user.email, message, incident)

    def fake_push(self, alert, incident):
        alert.pushes += 1
        alert.last_push = self.now
        # Pendant l'incident en cours, le téléphone de operateur2 est « éteint » : l'alerte est envoyée mais pas reçue.
        if alert.recipient != "operateur2" or timezone.now() - self.now > timedelta(days=1):
            alert.rang_at = alert.rang_at or self.now + timedelta(seconds=4)
        alert.save()
        self.delivery(f"push-{alert.pk}-0-{alert.pushes}", "Push", alert.recipient, "téléphone fictif", alert.message, incident)

    def delivery(self, event, channel, recipient, address, message, incident):
        row = Delivery.objects.create(event=event, channel=channel, recipient=recipient, address=address, message=message,
                                      incident=incident, status="accepté", finished=self.now + timedelta(seconds=2))
        Delivery.objects.filter(pk=row.pk).update(created=self.now)

    # --- Rejeu ---------------------------------------------------------------
    def replay(self, days):
        rng = random.Random(2026)
        end = timezone.now().replace(microsecond=0) - timedelta(minutes=3)
        steps = days * 72
        start = end - steps * STEP
        planned, actions = {}, []
        for ago, hour, values, events in STORY:
            first = round(((end - timedelta(days=ago)).replace(hour=hour, minute=0, second=0) - start) / STEP)
            planned.update({first + i: value for i, value in enumerate(values)})
            actions += [(start + first * STEP + timedelta(minutes=m), *rest) for m, *rest in events]
        first = steps - len(CURRENT) + 1
        planned.update({first + i: value for i, value in enumerate(CURRENT)})
        actions += [(start + first * STEP + timedelta(minutes=m), "chat", who, text) for m, who, text in CURRENT_CHAT]
        for day in range(days):   # activité courante du site
            for who, hour in (("operateur1", 8), ("operateur2", 9), ("admin", 10)):
                if rng.random() < .55:
                    at = (start + timedelta(days=day + 1)).replace(hour=hour, minute=rng.randrange(60))
                    if at < end:
                        actions.append((at, "login", who, ""))
        actions.append((start + timedelta(days=1), "threshold", "admin", ""))
        actions.sort(key=lambda a: a[0])

        for i in range(steps + 1):
            self.now = start + i * STEP
            while actions and actions[0][0] < self.now:
                self.act(*actions.pop(0))
            self.now = start + i * STEP
            value = planned.get(i, "normal")
            if value is None:
                services.tick(self.now)
            elif value == "panne":
                services.ingest(None, None, sensor_ok=False, now=self.now, **NODE)
            else:
                temp, hum = self.normal(rng, i) if value == "normal" else value
                services.ingest(round(temp, 1), round(hum), now=self.now, **NODE)
        self.now = end
        while actions:
            self.act(*actions.pop(0))

    @staticmethod
    def normal(rng, i):
        """Cycle du compresseur, rythme jour/nuit et bruit du capteur, toujours dans la plage."""
        day = math.sin(2 * math.pi * (i % 72 - 24) / 72)
        temp = 4.7 + .6 * day + .5 * math.sin(i * 1.3) + rng.gauss(0, .25)
        return min(7.4, max(2.6, temp)), min(70, max(36, 51 + 4 * day + rng.gauss(0, 2)))

    def act(self, at, action, who, text):
        self.now = at
        if action == "login":
            services.log("connexion", actor=who, target="site web", now=at)
            return
        if action == "threshold":
            services.log("seuils modifiés", actor=who, target="réfrigérateur 1", now=at, changements={"hum_max": [75, 80]})
            return
        incident = Incident.objects.filter(started__lte=at).order_by("-started", "-pk").first()
        if action == "seen":
            Alert.objects.filter(incident=incident, recipient=who).update(seen_at=at)
            services.log("alerte ouverte", actor=who, target=services.label(incident), now=at)
        elif action == "chat":
            ChatMessage.objects.create(incident=incident, author=who, text=text, at=at)
        else:
            Action.objects.create(incident=incident, author=who, message=text, at=at)
            services.log("intervention", actor=who, target=services.label(incident), now=at, message=text)
