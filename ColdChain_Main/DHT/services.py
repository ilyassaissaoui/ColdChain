from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from .models import Alert, Duty, Dht11, Incident, Settings


from .notifications import claim, dispatch, queue_messages, queue_push


def clock(config):
    offset = config.offset_minutes if settings.DEMO else 0
    return timezone.now() + timedelta(minutes=offset)


def notify(incident, now):
    elapsed = now - incident.started
    for level, hours in [(1, 0), (2, 1), (3, 2)]:
        if elapsed >= timedelta(hours=hours) and not incident.alerts.filter(level=level).exists():
            recipient = Duty.objects.select_related("user").get(level=level).user.username
            alert = Alert.objects.create(incident=incident, level=level, recipient=recipient, sent=now,
                                 message=f"Incident #{incident.pk} • niveau {level}. {incident.cause}")
            queue_messages("incident", level, f"alerte-{alert.pk}", incident, alert.message)
            queue_push(alert, incident)


@transaction.atomic
def ingest(temp, hum):
    config = Settings.objects.get(pk=1)
    now = clock(config)
    reasons = []
    for name, value, low, high in [("Température", temp, config.temp_min, config.temp_max),
                                    ("Humidité", hum, config.hum_min, config.hum_max)]:
        if value < low or value > high:
            reasons.append(f"{name} {value} hors intervalle [{low}, {high}]")
    incident = Incident.objects.filter(ended=None).first()
    if reasons and not incident:
        incident = Incident.objects.create(started=now, peak=temp, cause=" / ".join(reasons))
    if incident:
        if temp > incident.peak:
            incident.peak = temp
            incident.save(update_fields=["peak"])
        notify(incident, now)
    sample = Dht11.objects.create(temp=temp, hum=hum, dt=now, incident=incident)
    if temp > 25:
        message = f"Mesure #{sample.pk} • {now:%Y-%m-%d %H:%M:%S UTC} • {temp} °C, {hum} % • seuil TP de 25 °C dépassé."
        queue_messages("tp", 1, f"mesure-{sample.pk}", incident, message)
    return sample


@transaction.atomic
def tick():
    config = Settings.objects.get(pk=1)
    for incident in Incident.objects.filter(ended=None):
        notify(incident, clock(config))


def remind(now=None):
    """Relance l'alarme du téléphone tant que l'opérateur n'a pas acquitté et que l'incident est ouvert."""
    now = now or timezone.now()
    every = timedelta(minutes=settings.ALARM_REPEAT_MINUTES)
    queued = 0
    pending = Alert.objects.filter(acked_at=None, incident__ended=None,
                                   pushes__lt=settings.ALARM_MAX_PUSHES).select_related("incident")
    for alert in pending:
        if alert.pushes == 0 or now - alert.last_push >= every:
            queued += queue_push(alert, alert.incident)
    return queued


def run_cycle(max_deliveries=20):
    """Un passage complet : échéances d'escalade, puis envoi des notifications en attente.

    Appelé en boucle par « manage.py watch » (PC, VM, tâche permanente)
    ou par la route /api/tick/ (hébergement sans processus permanent).
    """
    tick()
    remind()
    sent = 0
    while sent < max_deliveries:
        delivery = claim()
        if not delivery:
            break
        dispatch(delivery)
        sent += 1
    return sent
