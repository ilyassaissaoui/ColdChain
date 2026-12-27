import secrets
from django.conf import settings
from rest_framework import generics
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from .models import Dht11, Settings
from .serializers import DHT11serialize, LegacySerializer
from .services import run_cycle


class SensorAccess(BasePermission):
    def has_permission(self, request, view):
        given = request.headers.get("X-Device-Key") or request.headers.get("X-Sensor-Key", "")
        return secrets.compare_digest(given.encode(), settings.SENSOR_KEY.encode())


@api_view(["GET"])
def Dlist(request):
    if not settings.DEBUG and not request.user.is_authenticated:
        return Response({"detail": "Connexion requise."}, status=403)
    serializer = LegacySerializer if request.path == "/api/get" else DHT11serialize
    return Response({"data": serializer(Dht11.objects.order_by("-dt", "-id"), many=True).data})


class Dhtviews(generics.CreateAPIView):
    permission_classes = [SensorAccess]
    authentication_classes = []
    queryset = Dht11.objects.all()
    serializer_class = DHT11serialize

    def create(self, request, *args, **kwargs):
        """Joint les seuils à la réponse : le nœud sait ainsi quand envoyer sans attendre sa prochaine mesure régulière."""
        response = super().create(request, *args, **kwargs)
        response.data = {**response.data, "limits": Settings.objects.values("temp_min", "temp_max", "hum_min", "hum_max").get(pk=1)}
        return response


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([])
def Tick(request):
    """Remplace « manage.py watch » quand aucun processus permanent n'est possible.

    Un service externe (cron-job.org, UptimeRobot...) appelle cette route chaque minute.
    La clé est lue dans l'en-tête X-Tick-Key (préférable) ou dans ?key=.
    """
    expected = settings.TICK_KEY
    given = request.headers.get("X-Tick-Key") or request.query_params.get("key", "")
    if not expected or not secrets.compare_digest(given.encode(), expected.encode()):
        return Response({"detail": "Clé invalide."}, status=403)
    return Response({"ok": True, "deliveries_processed": run_cycle()})
