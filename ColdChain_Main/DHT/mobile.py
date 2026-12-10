"""API utilisée par l'application téléphone (jeton) et par le tableau de bord (session)."""
from django.contrib.auth import authenticate
from django.db import transaction
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from .models import Action, Alert, ChatMessage, Delivery, Device, Dht11, Duty, Incident, Settings
import time

from .notifications import queue_chat_push, send_committed
from .services import clock

BOTH = [TokenAuthentication, SessionAuthentication]
PUSH_PREFIXES = ("ExponentPushToken[", "ExpoPushToken[")


class LoginThrottle(AnonRateThrottle):
    rate = "20/min"   # freine les essais de mots de passe


def level_of(user):
    duty = Duty.objects.filter(user=user).first()
    return duty.level if duty else None


def team_only(user):
    return user.is_superuser or Duty.objects.filter(user=user).exists()


def alert_dict(alert):
    return {"id": alert.pk, "incident": alert.incident_id, "level": alert.level, "recipient": alert.recipient,
            "message": alert.message, "sent": alert.sent, "pushes": alert.pushes,
            "rang_at": alert.rang_at, "seen_at": alert.seen_at, "acked_at": alert.acked_at,
            "ack_note": alert.ack_note}


@api_view(["POST"])
@authentication_classes([])
@permission_classes([])
@throttle_classes([LoginThrottle])
def login(request):
    user = authenticate(username=request.data.get("username", ""), password=request.data.get("password", ""))
    if not user or not user.is_active or not team_only(user):
        return Response({"detail": "Identifiants invalides."}, status=400)
    token, _ = Token.objects.get_or_create(user=user)
    return Response({"token": token.key, "username": user.username, "level": level_of(user),
                     "admin": user.is_superuser})


@api_view(["POST", "DELETE"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
def devices(request):
    token = str(request.data.get("token", ""))
    if request.method == "DELETE":
        Device.objects.filter(token=token, user=request.user).delete()
        return Response({"ok": True})
    if not token.startswith(PUSH_PREFIXES) or not token.endswith("]") or len(token) > 200:
        return Response({"detail": "Jeton push invalide."}, status=400)
    device, _ = Device.objects.update_or_create(
        token=token, defaults={"user": request.user, "platform": str(request.data.get("platform", ""))[:20],
                               "label": str(request.data.get("label", ""))[:80]})
    return Response({"ok": True, "id": device.pk})


@api_view(["POST"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
def test_alarm(request):
    """Envoie une alarme d'essai (sans incident) aux téléphones de l'utilisateur et renvoie le résultat."""
    results = []
    for device in Device.objects.filter(user=request.user):
        delivery = Delivery.objects.create(
            event=f"test-{device.pk}-{int(time.time())}", channel="Push", recipient=request.user.username,
            address=device.token, message="Alarme d'essai : si vous entendez cette sonnerie, l'alerte vous atteindra.")
        send_committed(delivery.pk)
        delivery.refresh_from_db()
        results.append({"device": device.pk, "status": delivery.status, "error": delivery.error})
    if not results:
        return Response({"detail": "Aucun téléphone enregistré pour ce compte."}, status=409)
    return Response({"results": results})


@api_view(["GET"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
def state(request):
    if not team_only(request.user):
        return Response({"detail": "Compte opérateur requis."}, status=403)
    now = clock(Settings.objects.get(pk=1))
    latest = Dht11.objects.exclude(dt=None).order_by("-dt", "-pk").first()
    incident = Incident.objects.filter(ended=None).first()
    mine = Alert.objects.filter(recipient=request.user.username, acked_at=None, incident__ended=None)
    return Response({
        "now": now, "user": {"username": request.user.username, "level": level_of(request.user)},
        "latest": None if not latest else {
            "temperature": latest.temp, "humidity": latest.hum, "date": latest.dt,
            "age_minutes": int((now - latest.dt).total_seconds() // 60)},
        "incident": None if not incident else {
            "id": incident.pk, "started": incident.started, "peak": incident.peak, "cause": incident.cause,
            "minutes": int((now - incident.started).total_seconds() // 60),
            "destroyed": (now - incident.started).total_seconds() > 36000},
        "alarms": [alert_dict(a) for a in mine.order_by("level")],
    })


@api_view(["POST"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
@transaction.atomic
def alarm_event(request, pk, action):
    """ring = le téléphone confirme la réception ; seen = alerte ouverte ; ack = acquittement (+ note)."""
    if action not in ("ring", "seen", "ack"):
        return Response({"detail": "Action inconnue."}, status=404)
    try:
        alert = Alert.objects.select_related("incident").get(pk=pk)
    except Alert.DoesNotExist:
        return Response({"detail": "Alerte introuvable."}, status=404)
    if alert.recipient != request.user.username and not request.user.is_superuser:
        return Response({"detail": "Cette alerte est adressée à un autre opérateur."}, status=403)
    now = clock(Settings.objects.get(pk=1))
    # Premier événement gagnant : un doublon réseau ne réécrit jamais l'heure d'origine.
    if action == "ring":
        Alert.objects.filter(pk=pk, rang_at=None).update(rang_at=now)
    elif action == "seen":
        Alert.objects.filter(pk=pk, seen_at=None).update(seen_at=now)
    else:
        note = str(request.data.get("note", "")).strip()[:1000]
        Alert.objects.filter(pk=pk, seen_at=None).update(seen_at=now)
        changed = Alert.objects.filter(pk=pk, acked_at=None).update(acked_at=now, ack_note=note)
        if changed and not alert.incident.ended:   # l'acquittement entre dans le journal d'audit de l'incident
            text = f"Alerte niveau {alert.level} acquittée par {alert.recipient}." + (f" Note : {note}" if note else "")
            Action.objects.create(incident=alert.incident, author=request.user.username, message=text, at=now)
    alert.refresh_from_db()
    return Response(alert_dict(alert))


def chat_dict(message, levels):
    return {"id": message.pk, "author": message.author, "level": levels.get(message.author),
            "text": message.text, "at": message.at}


@api_view(["GET", "POST"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
def chat(request):
    if not team_only(request.user):
        return Response({"detail": "Compte opérateur requis."}, status=403)
    levels = {d.user.username: d.level for d in Duty.objects.select_related("user")}
    if request.method == "POST":
        text = str(request.data.get("text", "")).strip()
        if not 1 <= len(text) <= 1000:
            return Response({"detail": "Message de 1 à 1000 caractères."}, status=400)
        with transaction.atomic():
            message = ChatMessage.objects.create(author=request.user.username, text=text,
                                                 at=clock(Settings.objects.get(pk=1)))
            queue_chat_push(message, request.user)
        return Response(chat_dict(message, levels), status=201)
    try:
        after = int(request.query_params.get("after", 0))
    except ValueError:
        after = 0
    messages = list(ChatMessage.objects.filter(pk__gt=after).order_by("-pk")[:200])[::-1]
    return Response({"messages": [chat_dict(m, levels) for m in messages]})
