"""Historique simulé du 5 au 26 décembre 2026, avec des incidents variés.

    python manage.py donnees_simulees             # ajoute l'historique (relançable : il remplace le précédent)
    python manage.py donnees_simulees --retirer   # l'enlève

Les mesures viennent de donnees/mesures_simulees_oujda.csv : la température d'une pièce à Oujda, calculée d'après la météo
réelle. La commande règle aussi les seuils du site sur LIMITS (conservation à température ambiante) : les incidents sont
les nuits froides, la journée la plus chaude, l'air sec et les coupures présents dans les données. Ils sont ouverts,
escaladés et clos par le vrai moteur, à leurs dates. Rien n'est envoyé, chaque incident porte la mention « Incident simulé »,
et l'incident réel en cours n'est pas touché (il se ferme seul à la prochaine mesure du capteur si elle est dans la plage).
"""
import csv
from datetime import datetime, timedelta, timezone as tz
from unittest.mock import patch

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from DHT import services
from DHT.models import Action, Alert, ChatMessage, Delivery, Dht11, Incident, Sensor, Settings

FILE = settings.BASE_DIR / "donnees" / "mesures_simulees_oujda.csv"
MARK = "Incident simulé (données de démonstration)."
LIMITS = {"temp_min": 15, "temp_max": 25, "hum_min": 35, "hum_max": 70}

# (jour, heure UTC, action, compte, texte)
STORY = [
    (7, "06:20", "seen", "operateur1", ""),
    (7, "06:44", "note", "operateur1", "Box Wi-Fi bloquée pendant la nuit, redémarrée."),
    (9, "05:10", "seen", "operateur1", ""),
    (9, "05:14", "chat", "operateur1", "Il fait 14 °C dans la salle, le chauffage est éteint."),
    (9, "07:05", "seen", "operateur2", ""),
    (9, "07:12", "chat", "operateur2", "Je passe le rallumer, la salle va mettre du temps à se réchauffer."),
    (9, "07:40", "note", "operateur2", "Chauffage rallumé. Minimum relevé : 13,4 °C."),
    (9, "15:12", "seen", "operateur1", ""),
    (9, "16:25", "note", "operateur1", "Capteur débranché pendant le ménage, rebranché."),
    (10, "06:15", "seen", "operateur1", ""),
    (10, "07:02", "chat", "operateur2", "Encore une nuit froide. Le chauffage s'arrête tout seul à 22 h."),
    (10, "08:30", "note", "operateur1", "Programmation du chauffage modifiée : maintien à 17 °C la nuit."),
    (13, "00:10", "seen", "operateur1", ""),
    (13, "00:14", "chat", "operateur1", "Plus aucune mesure. Coupure de courant dans le quartier ?"),
    (13, "00:52", "seen", "operateur2", ""),
    (13, "00:55", "chat", "operateur2", "Oui, tout le bâtiment est coupé."),
    (13, "09:40", "note", "operateur2", "Courant revenu après 10 h. Salle à 15,4 °C, dans la plage."),
    (14, "07:35", "seen", "operateur1", ""),
    (14, "08:05", "note", "operateur1", "Fenêtre restée entrouverte, refermée."),
    (15, "11:06", "seen", "operateur1", ""),
    (15, "11:30", "note", "operateur1", "Câble DATA du capteur desserré, refixé."),
    (16, "12:40", "seen", "operateur1", ""),
    (16, "13:48", "note", "operateur1", "Maintenance du réseau Wi-Fi, prévue par le service informatique."),
    (16, "15:05", "seen", "operateur1", ""),
    (16, "15:09", "chat", "operateur1", "Air très sec aujourd'hui, 31 % d'humidité."),
    (16, "16:20", "chat", "operateur2", "Mettez l'humidificateur près des étagères."),
    (16, "16:45", "note", "operateur1", "Humidificateur installé et mis en marche."),
    (16, "20:40", "seen", "operateur1", ""),
    (16, "20:58", "note", "operateur1", "Réservoir de l'humidificateur vide, rempli."),
    (16, "22:00", "seen", "operateur1", ""),
    (16, "22:08", "note", "operateur1", "Porte du couloir ouverte, refermée."),
    (17, "01:50", "seen", "operateur1", ""),
    (17, "07:05", "note", "operateur3", "Humidificateur arrêté dans la nuit : minuterie désactivée."),
    (18, "19:45", "seen", "operateur1", ""),
    (18, "22:05", "note", "operateur2", "Chargeur du capteur en panne, remplacé."),
    (19, "19:41", "seen", "operateur1", ""),
    (19, "19:46", "chat", "operateur1", "25,3 °C dans la salle, le chauffage tourne encore."),
    (19, "20:50", "seen", "operateur2", ""),
    (19, "20:54", "chat", "operateur2", "Coupez-le et aérez, il a fait très doux toute la journée."),
    (19, "21:45", "seen", "operateur3", ""),
    (19, "21:52", "note", "operateur3", "Chauffage coupé, salle aérée. Maximum relevé : 25,7 °C."),
    (21, "04:40", "seen", "operateur1", ""),
    (21, "08:40", "note", "operateur1", "Coupure de courant due à l'orage, capteur reparti seul."),
    (23, "16:30", "seen", "operateur1", ""),
    (23, "17:00", "note", "operateur1", "Multiprise éteinte par erreur, rallumée."),
    (25, "02:10", "seen", "operateur2", ""),
    (25, "07:45", "note", "operateur1", "Panne Internet du fournisseur pendant la nuit."),
    (25, "08:31", "seen", "operateur1", ""),
    (25, "08:50", "note", "operateur1", "Chauffage remis en marche."),
    (26, "05:05", "seen", "operateur1", ""),
    (26, "06:44", "seen", "operateur3", ""),
    (26, "06:48", "chat", "operateur3", "13,6 °C : le chauffage ne suffit plus, il gèle presque dehors."),
    (26, "08:20", "chat", "operateur1", "L'humidité monte aussi, 71 %. J'éloigne les cartons du mur."),
    (26, "09:10", "note", "operateur3", "Radiateur d'appoint installé, produits contrôlés."),
]


def read():
    """[(date, température, humidité)] ; température et humidité vides = lecture invalide du capteur."""
    try:
        with open(FILE, newline="", encoding="utf-8-sig") as stream:
            return sorted((parse_datetime(r["date"]), float(r["temperature"]) if r["temperature"] else None,
                           float(r["humidity"]) if r["humidity"] else None) for r in csv.DictReader(stream))
    except (OSError, KeyError, ValueError, TypeError) as error:
        raise CommandError(f"Fichier {FILE.name} illisible : {error}")


def remove(dates):
    old = list(Incident.objects.filter(actions__message=MARK).values_list("pk", flat=True))
    for model in (Delivery, ChatMessage, Action, Alert, Dht11):
        model.objects.filter(incident__in=old).delete()
    Incident.objects.filter(pk__in=old).delete()
    # Les dates du fichier, au millionième de seconde, ne peuvent pas être celles de vraies mesures.
    for i in range(0, len(dates), 500):
        Dht11.objects.filter(dt__in=dates[i:i + 500], incident=None).delete()


def fake_push(alert, incident):
    alert.pushes += 1
    alert.rang_at = alert.rang_at or alert.sent + timedelta(seconds=4)
    alert.save()


class Command(BaseCommand):
    help = "Ajoute (ou retire) l'historique simulé du 5 au 26 décembre 2026, sans aucune alerte réelle."

    def add_arguments(self, parser):
        parser.add_argument("--retirer", action="store_true", help="enlève l'historique simulé")

    @transaction.atomic
    def handle(self, retirer, **options):
        rows = read()
        remove([at for at, *_ in rows])
        if retirer:
            services.log("données simulées retirées", target=FILE.name)
            self.stdout.write("Historique simulé retiré. Les seuils ne changent pas : les régler dans la page Seuils.")
            return
        config, sensor = Settings.objects.filter(pk=1), Sensor.objects.filter(pk=1)
        limits, state = config.values(*LIMITS).get(), sensor.values().get()
        # Mis de côté le temps du rejeu : le moteur n'accepte qu'un incident ouvert à la fois.
        real = list(Incident.objects.filter(ended=None).values_list("pk", flat=True))
        Incident.objects.filter(pk__in=real).update(ended=timezone.now())
        config.update(**LIMITS)
        newest = Incident.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
        with patch.object(services, "queue_messages", lambda *args: None), patch.object(services, "queue_push", fake_push), \
                patch.object(services, "log", lambda *args, **details: None):
            self.replay(rows)
        added = Incident.objects.filter(pk__gt=newest)
        if added.filter(ended=None).exists():
            raise CommandError("Le dernier incident simulé n'est pas terminé : rien n'a été enregistré.")
        Action.objects.bulk_create([Action(incident=i, author=services.SYSTEM, message=MARK, at=i.started) for i in added])
        Incident.objects.filter(pk__in=real).update(ended=None)
        sensor.update(**state)
        changes = {k: [limits[k], v] for k, v in LIMITS.items() if limits[k] != v}
        if changes:
            services.log("seuils modifiés", target="réfrigérateur 1", changements=changes)
        services.log("données simulées ajoutées", target=FILE.name, mesures=len(rows), incidents=added.count())
        self.stdout.write(f"{len(rows)} mesures et {added.count()} incidents simulés ajoutés.")
        self.stdout.write("Seuils du site : {temp_min} à {temp_max} °C, {hum_min} à {hum_max} % d'humidité.".format(**LIMITS))

    def replay(self, rows):
        sensor = Sensor.objects.filter(pk=1)
        sensor.update(last_seen=None, offline=False, sensor_ok=True)
        story = [(datetime(2026, 12, day, *map(int, hour.split(":")), tzinfo=tz.utc), *rest) for day, hour, *rest in STORY]
        waiting, previous, running = [], None, False   # mesures normales sans incident : enregistrées par paquets
        for at, temp, hum in rows:
            gap = previous and at - previous > timedelta(minutes=25)
            if gap:
                Dht11.objects.bulk_create(waiting)
                waiting = []
                sensor.update(last_seen=previous)
                moment = previous + timedelta(minutes=10)
                while moment < at:   # ce que fait le réveil du serveur pendant que le capteur est muet
                    self.act(story, moment)
                    services.tick(moment)
                    moment += timedelta(minutes=10)
                running = True
            self.act(story, at)
            normal = temp is not None and LIMITS["temp_min"] <= temp <= LIMITS["temp_max"] and LIMITS["hum_min"] <= hum <= LIMITS["hum_max"]
            if normal and not running:
                waiting.append(Dht11(dt=at, temp=temp, hum=hum))
            else:
                running = services.ingest(temp, hum, sensor_ok=temp is not None, now=at).incident.ended is None
            previous = at
        Dht11.objects.bulk_create(waiting)
        self.act(story, timezone.now())

    @staticmethod
    def act(story, until):
        while story and story[0][0] <= until:
            at, action, who, text = story.pop(0)
            incident = Incident.objects.filter(started__lte=at).order_by("-started", "-pk").first()
            if action == "seen":
                Alert.objects.filter(incident=incident, recipient=who, sent__lte=at).update(seen_at=at)
            elif action == "chat":
                ChatMessage.objects.create(incident=incident, author=who, text=text, at=at)
            else:
                Action.objects.create(incident=incident, author=who, message=text, at=at)
