"""API utilisée par l'application téléphone (JWT) et par le tableau de bord (session)."""
from django.core import signing
from django.db import transaction
from django.db.models import Count, Max, Q
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Alert, ChatMessage, Delivery, Device, Dht11, Duty, Incident, Settings
import time

from .notifications import ALARM_TTL, RECEIPT_SALT, queue_chat_push, receipt_token, reception, send_committed
from .roles import BOTH, is_admin, level_of
from .services import clock, log

PUSH_PREFIXES = ("ExponentPushToken[", "ExpoPushToken[")


def team_only(user):
    return level_of(user) is not None


def alert_dict(alert):
    return {"id": alert.pk, "incident": alert.incident_id, "level": alert.level, "recipient": alert.recipient,
            "message": alert.message, "sent": alert.sent, "pushes": alert.pushes,
            "rang_at": alert.rang_at, "seen_at": alert.seen_at}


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
                               "label": str(request.data.get("label", ""))[:80],
                               "rings": request.data.get("rings") is True})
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
    latest = Dht11.objects.exclude(dt=None).exclude(temp=None).order_by("-dt", "-pk").first()
    incident = Incident.objects.filter(ended=None).first()
    # Une alerte reste active jusqu'à la fin de l'incident : l'opérateur ne peut pas l'arrêter.
    mine = Alert.objects.filter(recipient=request.user.username, incident__ended=None)
    return Response({
        "now": now, "user": {"username": request.user.username, "level": level_of(request.user)},
        "latest": None if not latest else {
            "temperature": latest.temp, "humidity": latest.hum, "date": latest.dt,
            "age_minutes": int((now - latest.dt).total_seconds() // 60)},
        "incident": None if not incident else {
            "id": incident.pk, "started": incident.started, "peak": incident.peak, "cause": incident.cause,
            "kind": incident.kind,
            "minutes": int((now - incident.started).total_seconds() // 60),
            "excursion_minutes": incident.excursion_minutes(now),
            "destroyed": incident.excursion_minutes(now) >= 600},
        # « receipt » et « round » : les mêmes que dans le message push, pour ne pas sonner deux fois.
        "alarms": [{**alert_dict(a), "round": incident.notifications, "receipt": receipt_token(a.pk)}
                   for a in mine.order_by("level")],
        "reception": reception(incident) if incident else [],
    })


def mark(alert, action, username, now):
    """Premier événement gagnant : un doublon réseau ne réécrit jamais l'heure d'origine."""
    rows = Alert.objects.filter(pk=alert.pk)
    if rows.filter(rang_at=None).update(rang_at=now) and action == "ring":   # vue = forcément reçue
        log("alerte reçue", actor=username, target=f"incident #{alert.incident_id}", now=now)
    if action == "seen" and rows.filter(seen_at=None).update(seen_at=now):
        log("alerte ouverte", actor=username, target=f"incident #{alert.incident_id}", now=now)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([])
@transaction.atomic
def receipt(request):
    """Accusé envoyé par le téléphone, même application fermée. La signature remplace la connexion.

    La réponse dit s'il faut encore sonner : non dès que l'incident est terminé.
    """
    event = request.data.get("event")
    try:
        pk = signing.loads(str(request.data.get("receipt", "")), salt=RECEIPT_SALT, max_age=2 * ALARM_TTL)
        alert = Alert.objects.select_related("incident").get(pk=pk)
    except (signing.BadSignature, Alert.DoesNotExist):
        return Response({"detail": "Accusé invalide."}, status=400)
    if event not in ("ring", "seen", "check"):
        return Response({"detail": "Événement inconnu."}, status=400)
    if event != "check":
        mark(alert, event, alert.recipient, clock(Settings.objects.get(pk=1)))
    return Response({"active": alert.incident.ended is None})


@api_view(["POST"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
@transaction.atomic
def alarm_event(request, pk, action):
    """ring = le téléphone confirme la réception ; seen = alerte ouverte. Aucune action n'arrête l'alerte."""
    if action not in ("ring", "seen"):
        return Response({"detail": "Action inconnue."}, status=404)
    try:
        alert = Alert.objects.select_related("incident").get(pk=pk)
    except Alert.DoesNotExist:
        return Response({"detail": "Alerte introuvable."}, status=404)
    if alert.recipient != request.user.username and not is_admin(request.user):
        return Response({"detail": "Cette alerte est adressée à un autre opérateur."}, status=403)
    now = clock(Settings.objects.get(pk=1))
    mark(alert, action, request.user.username, now)
    alert.refresh_from_db()
    return Response(alert_dict(alert))


def chat_dict(message, roles):
    return {"id": message.pk, "author": message.author, "role": roles.get(message.author, ""),
            "text": message.text, "at": message.at}


@api_view(["GET", "POST"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
def chat(request):
    """Conversation liée à un incident. Écriture possible uniquement pendant l'incident, lecture ensuite."""
    if not team_only(request.user):
        return Response({"detail": "Compte opérateur requis."}, status=403)
    roles = {d.user.username: d.get_level_display() for d in Duty.objects.select_related("user")}
    current = Incident.objects.filter(ended=None).first()
    if request.method == "POST":
        wanted = request.data.get("incident")
        if not current or (wanted is not None and str(wanted) != str(current.pk)):
            return Response({"detail": "La conversation est ouverte uniquement pendant un incident."}, status=409)
        text = str(request.data.get("text", "")).strip()
        if not 1 <= len(text) <= 1000:
            return Response({"detail": "Message de 1 à 1000 caractères."}, status=400)
        with transaction.atomic():
            message = ChatMessage.objects.create(incident=current, author=request.user.username, text=text,
                                                 at=clock(Settings.objects.get(pk=1)))
            queue_chat_push(message, request.user)
        return Response(chat_dict(message, roles), status=201)
    try:
        after = int(request.query_params.get("after", 0))
        incident = int(request.query_params["incident"]) if "incident" in request.query_params else current and current.pk
    except ValueError:
        return Response({"detail": "Paramètre invalide."}, status=400)
    messages = list(ChatMessage.objects.filter(incident=incident, pk__gt=after).order_by("-pk")[:200])[::-1] if incident else []
    return Response({"incident": incident, "open": bool(current and current.pk == incident),
                     "messages": [chat_dict(m, roles) for m in messages]})


@api_view(["GET"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
def conversations(request):
    """Conversations de l'équipe : celle de l'incident en cours, puis les précédentes (lecture seule)."""
    if not team_only(request.user):
        return Response({"detail": "Compte opérateur requis."}, status=403)
    rows = list(Incident.objects.annotate(count=Count("messages"), last=Max("messages"))
                .filter(Q(ended=None) | Q(count__gt=0)).order_by("-started", "-pk")[:50])
    last = ChatMessage.objects.in_bulk([i.last for i in rows if i.last])
    return Response([{"incident": i.pk, "open": i.ended is None, "kind": i.get_kind_display(), "started": i.started,
                      "count": i.count, "last_id": i.last,
                      "last": None if not i.last else {"author": last[i.last].author, "text": last[i.last].text[:120],
                                                       "at": last[i.last].at}} for i in rows])
