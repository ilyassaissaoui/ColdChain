"""Moteur d'incidents : ouverture, clôture automatique, excursion, escalade.

Règles (un réfrigérateur, un capteur) :
- un seul incident ouvert à la fois ; il se termine tout seul au retour à la normale, jamais par un utilisateur ;
- l'opérateur 1 est alerté tout de suite, puis l'opérateur 2 et l'opérateur 3, un de plus toutes les ESCALATE_EVERY_MINUTES ;
- un problème nouveau pendant un incident (trop froid après trop chaud, humidité, capteur) alerte aussi tout de suite ;
- un rappel toutes les NOTIFY_EVERY_MINUTES à tous les opérateurs déjà alertés : personne ne peut arrêter l'alerte ;
- à 5 h, 8 h et 10 h d'excursion de température, un message d'urgence part aux trois opérateurs ;
- le nœud est hors ligne après OFFLINE_AFTER_MINUTES sans message.
"""
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from .models import Action, Alert, Duty, Dht11, EventLog, Incident, Sensor, Settings
from .notifications import claim, dispatch, queue_messages, queue_push

SYSTEM = "système"
MILESTONES = (5, 8, 10)   # heures d'excursion ; à 10 h les réactifs sont compromis


def clock(config=None):
    config = config or Settings.objects.filter(pk=1).first()
    offset = config.offset_minutes if settings.DEMO and config else 0
    return timezone.now() + timedelta(minutes=offset)


def log(kind, actor=SYSTEM, target="", now=None, **details):
    return EventLog.objects.create(at=now or clock(), actor=actor, kind=kind, target=target, details=details)


def label(incident):
    return f"incident #{incident.pk}"


# --- Notifications et ordre d'alerte ----------------------------------------

def recipients(level):
    """Opérateurs actifs 1 à `level`. Si personne n'y figure, on passe au suivant, et à l'administrateur en dernier recours."""
    duties = list(Duty.objects.select_related("user").filter(user__is_active=True).order_by("level", "pk"))
    while level < Duty.ADMIN and not any(d.level <= level for d in duties):
        level += 1
    return level, [d for d in duties if d.level <= level]


def send_round(incident, now, level, reason=""):
    """Envoie un rappel aux opérateurs 1 à `level` (chacun s'ajoute aux précédents)."""
    level, duties = recipients(level)
    incident.level = max(incident.level, level)
    incident.notifications += 1
    for duty in duties:
        message = f"Incident #{incident.pk} • {duty.get_level_display()}. {reason or incident.cause}"
        alert, created = Alert.objects.get_or_create(
            incident=incident, level=duty.level, recipient=duty.user.username,
            defaults={"sent": now, "message": message})
        if not created and alert.message != message:
            alert.message = message
            alert.save(update_fields=["message"])
        queue_messages("incident", duty, f"alerte-{alert.pk}-{incident.notifications}", incident, message)
        queue_push(alert, incident)
    log("alerte envoyée", target=label(incident), now=now, rappel=incident.notifications,
        destinataires=[d.user.username for d in duties], motif=reason or incident.cause)


def notify(incident, now, news=""):
    """Fait avancer un incident ouvert : paliers d'excursion, opérateur suivant, rappel dû. `news` part sans attendre."""
    alerted = False
    hours = incident.excursion_minutes(now) // 60
    reached = max((m for m in MILESTONES if hours >= m), default=0)
    if reached > incident.milestone:
        incident.milestone = reached
        log("palier d'excursion", target=label(incident), now=now, heures=reached)
        text = (f"RÉACTIFS COMPROMIS : plus de {reached} h hors plage." if reached == MILESTONES[-1]
                else f"URGENT : {reached} h hors plage, réactifs perdus à {MILESTONES[-1]} h.")
        send_round(incident, now, len(Duty.OPERATORS), text)
        alerted = True

    # Calculé sur le temps écoulé : après un arrêt du serveur, on reprend directement au bon opérateur.
    elapsed = now - incident.started
    due = elapsed // timedelta(minutes=settings.NOTIFY_EVERY_MINUTES) + 1
    reached = min(len(Duty.OPERATORS), 1 + elapsed // timedelta(minutes=settings.ESCALATE_EVERY_MINUTES))
    if news or due > incident.rounds or reached > incident.level:
        incident.rounds = due
        if news or not alerted:   # le palier vient déjà de prévenir tout le monde
            send_round(incident, now, max(incident.level, reached), news)
    incident.save()


# --- Ouverture et clôture ----------------------------------------------------

def open_incident(kind, cause, now, temp=None):
    incident = Incident.objects.create(kind=kind, cause=cause, started=now, peak=temp,
                                       excursion_from=now if kind == Incident.TEMPERATURE else None)
    log("incident ouvert", target=label(incident), now=now, type=incident.get_kind_display(), cause=cause)
    return incident


def end_incident(incident, now, reason):
    """Seul endroit du code qui clôture un incident."""
    incident.ended = now
    incident.save(update_fields=["ended"])
    Action.objects.create(incident=incident, author=SYSTEM, message=f"Clôture automatique : {reason}", at=now, closed=True)
    log("incident terminé", target=label(incident), now=now, motif=reason,
        excursion_minutes=incident.excursion_minutes(now))


def diagnose(config, temp, hum, sensor_ok):
    """Type de problème révélé par ce message (None si tout est normal) et sa description."""
    if not sensor_ok:
        return Incident.SENSOR, "Capteur défaillant : lecture invalide signalée par le nœud"
    reasons = []
    kind = None
    if not config.temp_min <= temp <= config.temp_max:
        kind = Incident.TEMPERATURE
        reasons.append(f"Température {temp} hors intervalle [{config.temp_min}, {config.temp_max}]")
    if not config.hum_min <= hum <= config.hum_max:
        kind = kind or Incident.HUMIDITY
        reasons.append(f"Humidité {hum} hors intervalle [{config.hum_min}, {config.hum_max}]")
    return kind, " / ".join(reasons)


def symptoms(config, temp, hum, sensor_ok):
    if not sensor_ok or temp is None:
        return {"capteur"}
    return {name for name, bad in (("trop froid", temp < config.temp_min), ("trop chaud", temp > config.temp_max),
                                   ("trop sec", hum < config.hum_min), ("trop humide", hum > config.hum_max)) if bad}


def follow(incident, kind, cause, now, temp, hum):
    """Rattache le message à l'incident ouvert, ou le termine. Renvoie l'incident encore ouvert, sinon None."""
    if kind == incident.kind:
        return incident
    if kind == Incident.SENSOR and incident.kind in (Incident.TEMPERATURE, Incident.HUMIDITY):
        return incident   # sans mesure valable, rien ne prouve le retour à la normale
    if kind == Incident.TEMPERATURE and incident.kind == Incident.HUMIDITY:
        # Plus grave : même incident, l'excursion commence.
        incident.kind, incident.cause, incident.excursion_from = kind, cause, now
        incident.save()
        log("incident aggravé", target=label(incident), now=now, cause=cause)
        return incident
    end_incident(incident, now, {
        Incident.TEMPERATURE: f"température revenue dans la plage ({temp} °C).",
        Incident.HUMIDITY: f"humidité revenue dans la plage ({hum} %).",
        Incident.OFFLINE: "le nœud envoie à nouveau des messages.",
        Incident.SENSOR: "le capteur fournit à nouveau des mesures valides.",
    }[incident.kind])
    return None


@transaction.atomic
def ingest(temp, hum, sensor_ok=True, device_id="", firmware="", now=None):
    """`now` n'est fourni que par le générateur de données de démonstration, pour rejouer le passé."""
    config = Settings.objects.get(pk=1)
    now = now or clock(config)
    if not sensor_ok:
        temp = hum = None

    sensor, _ = Sensor.objects.get_or_create(pk=1)
    if sensor.offline:
        log("nœud en ligne", actor="capteur", now=now)
    sensor.last_seen, sensor.sensor_ok, sensor.offline = now, sensor_ok, False
    sensor.device_id, sensor.firmware = device_id or sensor.device_id, firmware or sensor.firmware
    sensor.save()

    kind, cause = diagnose(config, temp, hum, sensor_ok)
    current = Incident.objects.filter(ended=None).first()
    incident = follow(current, kind, cause, now, temp, hum) if current else None
    news = ""
    if kind and not incident:
        incident = open_incident(kind, cause, now, temp)
    elif incident:   # chaque nouveau problème alerte une fois ; un capteur instable ne fait donc pas sonner sans arrêt
        known = set().union(*(symptoms(config, *row) for row in
                              incident.samples.values_list("temp", "hum", "sensor_ok").distinct()))
        news = cause if symptoms(config, temp, hum, sensor_ok) - known else ""
    # La mesure qui ramène à la normale appartient encore à l'incident qu'elle termine.
    sample = Dht11.objects.create(temp=temp, hum=hum, sensor_ok=sensor_ok, dt=now, incident=incident or current)
    if kind:
        log("mesure hors plage" if sensor_ok else "lecture invalide", actor="capteur", target=label(incident), now=now,
            température=temp, humidité=hum)
    if incident:
        middle = (config.temp_min + config.temp_max) / 2   # la valeur la plus éloignée : maximum si trop chaud, minimum si trop froid
        if temp is not None and (incident.peak is None or abs(temp - middle) > abs(incident.peak - middle)):
            incident.peak = temp
        notify(incident, now, news)
    if temp is not None and temp > 25:
        message = f"Mesure #{sample.pk} • {now:%Y-%m-%d %H:%M:%S UTC} • {temp} °C, {hum} % • seuil TP de 25 °C dépassé."
        for duty in Duty.objects.select_related("user").filter(level=1, user__is_active=True).order_by("pk"):
            queue_messages("tp", duty, f"mesure-{sample.pk}", incident, message)
    return sample


def check_offline(now):
    sensor = Sensor.objects.filter(pk=1, offline=False).exclude(last_seen=None).first()
    limit = settings.OFFLINE_AFTER_MINUTES
    if not sensor or now - sensor.last_seen < timedelta(minutes=limit):
        return
    sensor.offline = True
    sensor.save(update_fields=["offline"])
    log("nœud hors ligne", now=now, dernière_mesure=sensor.last_seen.isoformat())
    # Si un incident est déjà ouvert il continue : un seul incident ouvert par réfrigérateur.
    if not Incident.objects.filter(ended=None).exists():
        open_incident(Incident.OFFLINE, f"Nœud hors ligne : aucune mesure depuis {limit} min "
                                        f"(coupure de courant, Wi-Fi ou panne du nœud)", now)


@transaction.atomic
def tick(now=None):
    now = now or clock()
    check_offline(now)
    for incident in Incident.objects.filter(ended=None):
        notify(incident, now)


def run_cycle(max_deliveries=20):
    """Un passage complet : hors ligne, rappels et opérateur suivant, puis envoi des notifications en attente.

    Appelé en boucle par « manage.py watch » (PC, VM, tâche permanente)
    ou par la route /api/tick/ (hébergement sans processus permanent).
    """
    tick()
    sent = 0
    while sent < max_deliveries:
        delivery = claim()
        if not delivery:
            break
        dispatch(delivery)
        sent += 1
    return sent
