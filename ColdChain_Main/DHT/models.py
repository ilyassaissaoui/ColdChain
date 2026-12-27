from django.conf import settings
from django.utils import timezone
from django.db import models

class Dht11(models.Model):
    temp = models.FloatField(null=True)
    hum = models.FloatField(null=True)
    dt = models.DateTimeField(null=True, default=timezone.now)
    sensor_ok = models.BooleanField(default=True)   # False : lecture invalide signalée par le nœud (temp et hum vides)

    incident = models.ForeignKey("Incident", null=True, on_delete=models.PROTECT, related_name="samples")


class Settings(models.Model):
    temp_min = models.FloatField(default=2)
    temp_max = models.FloatField(default=8)
    hum_min = models.FloatField(default=30)
    hum_max = models.FloatField(default=80)
    offset_minutes = models.PositiveIntegerField(default=0)

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.temp_min >= self.temp_max or not 0 <= self.hum_min < self.hum_max <= 100:
            raise ValidationError("Vérifier les bornes de température et d’humidité.")

    def __str__(self):
        return "Réfrigérateur 1"


class Sensor(models.Model):
    """Le nœud IoT du réfrigérateur (un seul). « last_seen » sert à la détection hors ligne."""
    device_id = models.CharField(max_length=60, blank=True)
    firmware = models.CharField(max_length=20, blank=True)
    last_seen = models.DateTimeField(null=True)
    sensor_ok = models.BooleanField(default=True)
    offline = models.BooleanField(default=False)


class Incident(models.Model):
    TEMPERATURE, HUMIDITY, OFFLINE, SENSOR = "temperature", "humidity", "offline", "sensor"
    KINDS = [(TEMPERATURE, "Température"), (HUMIDITY, "Humidité"),
             (OFFLINE, "Nœud hors ligne"), (SENSOR, "Capteur défaillant")]

    fridge = models.PositiveSmallIntegerField(default=1)
    kind = models.CharField(max_length=12, choices=KINDS, default=TEMPERATURE)
    started = models.DateTimeField()
    ended = models.DateTimeField(null=True)           # posé uniquement par le moteur, au retour à la normale
    peak = models.FloatField(null=True)
    cause = models.TextField()
    # Excursion : seule la température compte pour la règle des 10 h.
    excursion_from = models.DateTimeField(null=True)
    milestone = models.PositiveSmallIntegerField(default=0)   # dernier palier franchi : 5, 8 ou 10 h
    # Alerte : personne ne l'arrête, elle dure jusqu'au retour à la normale
    level = models.PositiveSmallIntegerField(default=1)       # dernier opérateur alerté (1, 2 ou 3)
    rounds = models.PositiveIntegerField(default=0)           # rang du dernier rappel
    notifications = models.PositiveIntegerField(default=0)    # total des rappels émis

    def excursion_minutes(self, now):
        if not self.excursion_from:
            return 0
        return max(0, int(((self.ended or now) - self.excursion_from).total_seconds() // 60))

    class Meta:
        constraints = [models.UniqueConstraint(fields=["fridge"], condition=models.Q(ended=None),
                                              name="one_open_incident")]


class Duty(models.Model):
    """Rôle d'un compte : l'administrateur, ou l'un des trois opérateurs, alertés dans l'ordre 1, 2, 3."""
    OPERATORS = (1, 2, 3)
    ADMIN = 4
    ROLES = [(1, "Opérateur 1"), (2, "Opérateur 2"), (3, "Opérateur 3"), (ADMIN, "Administrateur")]

    level = models.PositiveSmallIntegerField(choices=ROLES)
    user = models.OneToOneField("auth.User", on_delete=models.PROTECT)
    phone = models.CharField(max_length=30, blank=True)

    def __str__(self):
        return f"{self.get_level_display()} • {self.user}"


class Alert(models.Model):
    incident = models.ForeignKey(Incident, on_delete=models.PROTECT, related_name="alerts")
    level = models.PositiveSmallIntegerField()
    recipient = models.CharField(max_length=150)
    message = models.TextField()
    sent = models.DateTimeField()
    # Suivi de l'alarme sur téléphone (vide tant que l'événement n'a pas eu lieu)
    pushes = models.PositiveSmallIntegerField(default=0)          # envois au service push (relances comprises)
    last_push = models.DateTimeField(null=True, blank=True)       # heure réelle du dernier envoi
    rang_at = models.DateTimeField(null=True, blank=True)         # le téléphone a confirmé la réception
    seen_at = models.DateTimeField(null=True, blank=True)         # l'opérateur a ouvert l'alerte

    class Meta:
        constraints = [models.UniqueConstraint(fields=["incident", "level", "recipient"],
                                               name="one_alert_per_recipient")]


class Action(models.Model):
    incident = models.ForeignKey(Incident, on_delete=models.PROTECT, related_name="actions")
    author = models.CharField(max_length=150)
    message = models.TextField()
    at = models.DateTimeField()
    closed = models.BooleanField(default=False)


class NotificationRoute(models.Model):
    duty = models.OneToOneField(Duty, on_delete=models.CASCADE)
    email = models.EmailField()
    chat_id = models.BigIntegerField()
    mode = models.CharField(max_length=12, choices=[("tp", "TP > 25 °C"), ("incident", "Escalade")])


class Delivery(models.Model):
    event = models.CharField(max_length=80)
    channel = models.CharField(max_length=12)
    recipient = models.CharField(max_length=150)
    address = models.CharField(max_length=254)
    message = models.TextField()
    incident = models.ForeignKey(Incident, null=True, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    finished = models.DateTimeField(null=True)
    status = models.CharField(max_length=20, default="en attente")
    error = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "channel"], name="unique_external_delivery")]


class Device(models.Model):
    """Téléphone d'un opérateur : jeton du service push Expo."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="devices")
    token = models.CharField(max_length=200, unique=True)
    platform = models.CharField(max_length=20, blank=True)
    label = models.CharField(max_length=80, blank=True)
    rings = models.BooleanField(default=False)   # l'application contient la sonnerie native (Android)
    created = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)


class ChatMessage(models.Model):
    """Conversation de l'équipe à propos d'un incident : on y écrit seulement tant qu'il est ouvert."""
    incident = models.ForeignKey(Incident, null=True, on_delete=models.PROTECT, related_name="messages")
    author = models.CharField(max_length=150)
    text = models.TextField()
    at = models.DateTimeField()


class EventLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise TypeError("Le journal d'événements est en lecture seule.")

    def delete(self):
        raise TypeError("Le journal d'événements est en lecture seule.")


class EventLog(models.Model):
    """Journal d'audit : on y ajoute des lignes, on ne les modifie ni ne les supprime jamais."""
    at = models.DateTimeField(db_index=True)
    actor = models.CharField(max_length=150)          # nom du compte, ou « système » / « capteur »
    kind = models.CharField(max_length=40, db_index=True)
    target = models.CharField(max_length=120, blank=True)
    details = models.JSONField(default=dict)

    objects = EventLogQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if self.pk:
            raise TypeError("Le journal d'événements est en lecture seule.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError("Le journal d'événements est en lecture seule.")
