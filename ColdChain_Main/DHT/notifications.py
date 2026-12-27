import json
import smtplib
import ssl
from datetime import timedelta
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import truststore
from django.conf import settings
from django.core import signing
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone

from .models import Alert, ChatMessage, Delivery, Device, Duty, NotificationRoute


def queue_messages(mode, duty, event, incident, message):
    """Met en file l'e-mail (et Telegram s'il est configuré) destinés à ce compte."""
    route = NotificationRoute.objects.filter(mode=mode, duty=duty).first()
    recipient = duty.user.username

    if route:
        event = f"{event}-{duty.pk}"
        targets = [
            ("Gmail", route.email),
            ("Telegram", str(route.chat_id)),
        ]
    elif mode == "incident" and duty.user.email and settings.EMAIL_HOST_USER:
        targets = [("Gmail", duty.user.email)]   # adresse saisie par l'administrateur à la création du compte
    elif mode == "tp" and not NotificationRoute.objects.exists():
        targets = []

        if settings.EMAIL_HOST_USER and (settings.EMAIL_HOST_PASSWORD or settings.BREVO_API_KEY) and settings.ALERT_EMAIL_TO:
            targets.append(("Gmail", settings.ALERT_EMAIL_TO))

        if settings.TELEGRAM_TOKEN and settings.TELEGRAM_CHAT_ID:
            targets.append(("Telegram", str(settings.TELEGRAM_CHAT_ID)))
    else:
        return

    for channel, address in targets:
        delivery, created = Delivery.objects.get_or_create(
            event=event,
            channel=channel,
            defaults={
                "address": address,
                "recipient": recipient,
                "message": message,
                "incident": incident,
            },
        )

        if created and mode == "tp" and not route:
            transaction.on_commit(lambda pk=delivery.pk: send_committed(pk))


def send_committed(pk):
    updated = Delivery.objects.filter(pk=pk, status="en attente").update(
        status="en cours"
    )
    if updated:
        dispatch(Delivery.objects.get(pk=pk))


def telegram(token, method, **fields):
    request = Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=urlencode(fields).encode("utf-8"),
    )

    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urlopen(request, timeout=10, context=context) as response:
        data = json.load(response)

    if not data.get("ok"):
        raise ValueError("Réponse Telegram invalide")

    return data["result"]


@transaction.atomic
def claim():
    delivery = Delivery.objects.filter(status="en attente").order_by("pk").first()
    if delivery:
        delivery.status = "en cours"
        delivery.save(update_fields=["status"])
    return delivery


def dispatch(delivery):
    try:
        if delivery.channel == "Gmail":
            mail = EmailMessage(
                "Cold Chain | Alerte",
                delivery.message,
                settings.EMAIL_HOST_USER,
                [delivery.address],
            )
            if mail.send() != 1:
                raise ValueError("Envoi Gmail non confirmé")
        elif delivery.channel == "Push":
            send_push(delivery)
        else:
            telegram(
                settings.TELEGRAM_TOKEN,
                "sendMessage",
                chat_id=delivery.address,
                text=delivery.message,
            )

        delivery.status = "accepté"

    except (OSError, ValueError, smtplib.SMTPException) as error:
        delivery.status = "à vérifier"
        code = getattr(error, "smtp_code", None)
        if isinstance(error, HTTPError):
            code = error.code
        reason = str(error) if isinstance(error, ValueError) else ""
        delivery.error = f"{type(error).__name__} {code or ''} {reason}".strip()[:200]

    delivery.finished = timezone.now()
    delivery.save(update_fields=["status", "finished", "error"])


# --- Notifications push sur téléphone (service Expo) -------------------------

def expo_push(messages):
    """Envoie une liste de messages au service push Expo et renvoie la liste des « tickets »."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if settings.EXPO_ACCESS_TOKEN:
        headers["Authorization"] = f"Bearer {settings.EXPO_ACCESS_TOKEN}"
    request = Request(settings.EXPO_PUSH_URL, data=json.dumps(messages).encode("utf-8"), headers=headers)
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urlopen(request, timeout=10, context=context) as response:
        data = json.load(response)
    tickets = data.get("data")
    if not isinstance(tickets, list) or len(tickets) != len(messages):
        raise ValueError("Réponse Expo invalide")
    return tickets


RECEIPT_SALT = "accuse-alarme"
ALARM_TTL = 24 * 3600   # un téléphone éteint reçoit l'alerte à son rallumage


def receipt_token(alert_id):
    """Droit limité, joint à l'alerte : confirmer SA réception, sans donner accès au compte."""
    return signing.dumps(alert_id, salt=RECEIPT_SALT)


def ring_message(delivery, data):
    """Message « données seules » : Android réveille l'application, qui sonne elle-même (écran verrouillé compris).

    Le texte n'est pas dans « title »/« body » : le système afficherait alors une simple notification.
    """
    return {"to": delivery.address, "data": {**data, "text": delivery.message}, "contentAvailable": True, "priority": "high"}


def push_message(delivery):
    """Contenu du message push. L'événement est « push-<alerte>-<appareil>-<n°> » ou « chat-<message>-<appareil> »."""
    parts = delivery.event.split("-")
    rings = Device.objects.filter(token=delivery.address, rings=True).exists()
    if parts[0] == "test" and rings:
        return {**ring_message(delivery, {"kind": "test", "heading": "TEST alarme Cold Chain"}), "ttl": 600}
    if parts[0] == "test":
        return {"to": delivery.address, "title": "TEST alarme Cold Chain", "body": delivery.message,
                "data": {"kind": "test"}, "priority": "high", "channelId": "coldchain-alarm",
                "sound": "alarme.wav", "ttl": 600}
    if parts[0] == "chat":
        return {"to": delivery.address, "title": delivery.recipient, "body": delivery.message,
                "data": {"kind": "chat", "message_id": int(parts[1]),
                         "incident_id": ChatMessage.objects.get(pk=parts[1]).incident_id},
                "priority": "high", "channelId": "coldchain-chat", "ttl": 3600}
    if rings:
        return {**ring_message(delivery, {
            "kind": "alarm", "alert_id": int(parts[1]), "incident_id": delivery.incident_id,
            "round": delivery.incident.notifications, "receipt": receipt_token(int(parts[1])),
            "heading": f"ALARME Cold Chain • incident #{delivery.incident_id}"}),
            "ttl": ALARM_TTL, "collapseId": f"alarme-{parts[1]}"}   # éteint longtemps : un seul message, le dernier
    return {"to": delivery.address,
            "title": f"ALARME Cold Chain • incident #{delivery.incident_id}",
            "body": delivery.message,
            "data": {"kind": "alarm", "alert_id": int(parts[1]), "incident_id": delivery.incident_id,
                     "attempt": int(parts[3])},
            "priority": "high", "channelId": "coldchain-alarm", "sound": "alarme.wav", "ttl": ALARM_TTL}


def send_push(delivery):
    ticket = expo_push([push_message(delivery)])[0]
    if ticket.get("status") != "ok":
        error = (ticket.get("details") or {}).get("error") or ticket.get("message") or "refusé"
        if error == "DeviceNotRegistered":   # application désinstallée : on oublie ce téléphone
            Device.objects.filter(token=delivery.address).delete()
        raise ValueError(str(error)[:120])


def queue_push(alert, incident):
    """Met en file un envoi push de cette alerte vers chaque téléphone de son destinataire."""
    devices = list(Device.objects.filter(user__username=alert.recipient))
    if not devices:
        return 0
    attempt = alert.pushes + 1
    for device in devices:
        delivery, created = Delivery.objects.get_or_create(
            event=f"push-{alert.pk}-{device.pk}-{attempt}", channel="Push",
            defaults={"recipient": alert.recipient, "address": device.token,
                      "message": alert.message, "incident": incident})
        if created:
            transaction.on_commit(lambda pk=delivery.pk: send_committed(pk))
    Alert.objects.filter(pk=alert.pk).update(pushes=attempt, last_push=timezone.now())
    alert.pushes = attempt
    return len(devices)


def queue_chat_push(message, author_user):
    """Prévient les téléphones des autres membres d'un nouveau message de la conversation."""
    count = 0
    for device in Device.objects.exclude(user=author_user):
        delivery, created = Delivery.objects.get_or_create(
            event=f"chat-{message.pk}-{device.pk}", channel="Push",
            defaults={"recipient": message.author, "address": device.token, "message": message.text[:200]})
        if created:
            transaction.on_commit(lambda pk=delivery.pk: send_committed(pk))
            count += 1
    return count


ROLE_NAMES = dict(Duty.ROLES)


def reception(incident):
    """Où en est l'alerte pour chaque destinataire, comme les coches d'une messagerie.

    seen > received > sent > sending > failed > none (aucun téléphone enregistré).
    « received » est annoncé par le téléphone lui-même ; « sent » veut seulement dire que le service push l'a acceptée.
    Les opérateurs suivants sont « planned » : `at` est l'heure de leur alerte si rien ne rentre dans l'ordre d'ici là.
    """
    phones = {d.user.username: d for d in Duty.objects.select_related("user")}
    rows = []
    for alert in incident.alerts.order_by("level", "pk"):
        if alert.seen_at:
            state, at = "seen", alert.seen_at
        elif alert.rang_at:
            state, at = "received", alert.rang_at
        else:
            last = {d.status for d in Delivery.objects.filter(
                channel="Push", event__startswith=f"push-{alert.pk}-", event__endswith=f"-{alert.pushes}")}
            state = ("none" if not alert.pushes else "sent" if "accepté" in last
                     else "failed" if last == {"à vérifier"} else "sending")
            at = alert.sent
        duty = phones.get(alert.recipient)
        rows.append({"alert": alert.pk, "recipient": alert.recipient, "role": ROLE_NAMES.get(alert.level, ""),
                     "state": state, "at": at, "phone": duty.phone if duty else ""})
    if incident.ended:
        return rows
    for duty in sorted(phones.values(), key=lambda d: d.level):
        if incident.level < duty.level < Duty.ADMIN and duty.user.is_active:
            rows.append({"alert": None, "recipient": duty.user.username, "role": duty.get_level_display(), "state": "planned",
                         "at": incident.started + timedelta(minutes=settings.ESCALATE_EVERY_MINUTES * (duty.level - 1)),
                         "phone": duty.phone})
    return rows
