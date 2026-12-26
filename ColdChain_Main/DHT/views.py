import csv
from datetime import timedelta
from statistics import median
from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_aware
from django.views.decorators.http import require_POST
from openpyxl import Workbook
from .models import Dht11, Incident, Sensor, Settings, Action
from .roles import is_admin, level_of, role_required
from .notifications import reception
from .services import acknowledge, clock, log
from .serializers import DHT11serialize


def test(request):
    return HttpResponse("je suis ilyass")


@role_required
def home(request, **kwargs):
    """Toutes les pages du site : React affiche celle qui correspond à l'adresse."""
    return render(request, "home.html")


@role_required
def admin_page(request):
    return render(request, "home.html") if is_admin(request.user) else redirect("/")


def period(request, now):
    if "start" in request.GET or "end" in request.GET:
        start = parse_datetime(request.GET.get("start", ""))
        end = parse_datetime(request.GET.get("end", ""))
        if not start or not end or not is_aware(start) or not is_aware(end) or start >= end:
            raise ValueError("Choisir deux dates avec un fuseau et une fin après le début.")
    else:
        start, end = now - timedelta(hours=24), now
    return Dht11.objects.filter(dt__range=(start, end)).order_by("dt", "id")


def anomaly():
    points = list(Dht11.objects.exclude(temp=None).exclude(dt=None).order_by("-dt", "-id")[:9])
    if len(points) < 9:
        return "Apprentissage • 9 mesures consécutives nécessaires."
    slopes = []
    for newer, older in zip(points, points[1:]):
        minutes = (newer.dt - older.dt).total_seconds() / 60
        if not 15 <= minutes <= 25:
            return "Cadence irrégulière • attendre 9 mesures espacées de 15 à 25 min."
        slopes.append((newer.temp - older.temp) * 20 / minutes)
    baseline = median(slopes[1:])
    deviation = median(abs(s - baseline) for s in slopes[1:])
    limit = max(1, 3 * 1.4826 * deviation)
    unusual = slopes[0] > baseline + limit
    status = "Réchauffement inhabituel" if unusual else "Évolution habituelle"
    return f"{status} • variation {slopes[0]:+.1f} °C/20 min, limite {baseline + limit:+.1f}."


RECENT, PAGE = 5, 20
LIMIT_MINUTES = 600   # 10 h hors plage : réactifs compromis


def status_of(sensor, incident):
    """État du réfrigérateur affiché en tête du tableau de bord."""
    if incident and incident.kind in (Incident.TEMPERATURE, Incident.HUMIDITY):
        return "alert"   # prioritaire : le silence du nœud est signalé à part
    if sensor and sensor.offline:
        return "offline"
    if sensor and not sensor.sensor_ok:
        return "sensor"
    return "normal"


def incident_summary(item, now):
    seconds = ((item.ended or now) - item.started).total_seconds()
    excursion = item.excursion_minutes(now)
    return {"id": item.pk, "started": item.started, "ended": item.ended,
            "kind": item.kind, "kind_label": item.get_kind_display(),
            "minutes": int(seconds // 60), "destroyed": excursion >= LIMIT_MINUTES,
            "excursion_minutes": excursion if item.excursion_from else None, "limit_minutes": LIMIT_MINUTES,
            "level": item.level, "notifications": item.notifications,
            "acked_by": item.acked_by, "acked_at": item.acked_at,
            "peak": item.peak, "cause": item.cause, "samples": item.sample_count}


def incident_log(item, now):
    return {**incident_summary(item, now),
            "alerts": list(item.alerts.order_by("level").values(
                "id", "level", "recipient", "message", "sent", "pushes", "rang_at", "seen_at", "acked_at", "ack_note")),
            "reception": reception(item),
            "deliveries": list(item.delivery_set.order_by("created", "pk").values(
                "id", "channel", "recipient", "status", "message", "created", "finished", "error")),
            "actions": list(item.actions.order_by("at", "id").values("at", "author", "message", "closed"))}


@role_required
def dashboard(request):
    config = Settings.objects.get(pk=1)
    now = clock(config)
    try:
        samples = period(request, now)
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    latest = Dht11.objects.exclude(dt=None).exclude(temp=None).order_by("-dt", "-pk").first()
    sensor = Sensor.objects.filter(pk=1).first()
    incidents = Incident.objects.annotate(sample_count=Count("samples")).order_by("-started", "-pk")[:RECENT]
    return JsonResponse({"now": now, "demo": settings.DEMO, "user": request.user.username,
                         "level": level_of(request.user),
                         "status": status_of(sensor, Incident.objects.filter(ended=None).first()),
                         "sensor": None if not sensor else {
                             "device_id": sensor.device_id, "firmware": sensor.firmware,
                             "last_seen": sensor.last_seen, "offline": sensor.offline, "sensor_ok": sensor.sensor_ok},
                         "limits": {"temp_min": config.temp_min, "temp_max": config.temp_max,
                                    "hum_min": config.hum_min, "hum_max": config.hum_max},
                         "latest": DHT11serialize(latest).data if latest else None,
                         "data": DHT11serialize(samples, many=True).data, "trend": anomaly(),
                         "incidents": [incident_log(i, now) for i in incidents]})


@role_required
def incident_list(request):
    rows = Incident.objects.annotate(sample_count=Count("samples")).order_by("-started", "-pk")
    if request.GET.get("kind") in dict(Incident.KINDS):
        rows = rows.filter(kind=request.GET["kind"])
    page = int(request.GET["page"]) if request.GET.get("page", "").isdecimal() else 0
    now = clock(Settings.objects.get(pk=1))
    return JsonResponse({"count": rows.count(), "page": page, "page_size": PAGE,
                         "kinds": [{"value": value, "label": text} for value, text in Incident.KINDS],
                         "incidents": [incident_summary(i, now) for i in rows[page * PAGE:(page + 1) * PAGE]]})


@role_required
def incident_detail(request, pk):
    item = get_object_or_404(Incident.objects.annotate(sample_count=Count("samples")), pk=pk)
    return JsonResponse(incident_log(item, clock(Settings.objects.get(pk=1))))


@role_required
@require_POST
@transaction.atomic
def intervene(request, pk):
    """Commentaire d'intervention. La clôture n'existe pas ici : seul le moteur termine un incident."""
    incident = get_object_or_404(Incident, pk=pk)
    if request.POST.get("close") == "1":
        return JsonResponse({"error": "La clôture est automatique, au retour à la normale."}, status=403)
    message = request.POST.get("message", "").strip()
    if not 1 <= len(message) <= 2000:
        return JsonResponse({"error": "Saisir une intervention de 1 à 2000 caractères."}, status=400)
    now = clock(Settings.objects.get(pk=1))
    Action.objects.create(incident=incident, author=request.user.username, message=message, at=now)
    log("intervention", actor=request.user.username, target=f"incident #{incident.pk}", now=now, message=message)
    return JsonResponse({"ok": True})


@role_required
@require_POST
@transaction.atomic
def take_charge(request, pk):
    """« Je prends en charge » : ouvert à tous les rôles, arrête les rappels."""
    incident = get_object_or_404(Incident, pk=pk)
    note = request.POST.get("note", "").strip()[:1000]
    now = clock(Settings.objects.get(pk=1))
    if not acknowledge(incident, request.user.username, now, note):
        return JsonResponse({"error": "Incident déjà pris en charge ou terminé."}, status=409)
    incident.alerts.filter(recipient=request.user.username).update(acked_at=now, ack_note=note)
    return JsonResponse({"ok": True})


@role_required
def export(request, kind):
    try:
        samples = period(request, clock(Settings.objects.get(pk=1)))
    except ValueError as error:
        return HttpResponse(str(error), status=400)
    if kind == "xlsx":
        response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        book = Workbook(write_only=True)
        sheet = book.create_sheet("Mesures")
        write = sheet.append
    elif kind == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response.write("\ufeff")
        write = csv.writer(response, delimiter=";").writerow
    else:
        return HttpResponse(status=404)
    write(["ID", "Date UTC", "Température (°C)", "Humidité (%)", "Incident"])
    for row in samples.iterator():
        write([row.pk, row.dt.isoformat(), row.temp, row.hum, row.incident_id])
    if kind == "xlsx":
        book.save(response)
    response["Content-Disposition"] = f'attachment; filename="mesures.{kind}"'
    return response
