"""Réception MQTT : un message du capteur suit le même chemin qu'un POST HTTP.

    ESP8266 --publish--> Mosquitto --subscribe--> mqtt_subscriber --> serializer --> ingest() --> SQLite

Le format est celui du TP : {"temperature": 25.0, "humidity": 40}
"""
import json

from .serializers import DHT11serialize


def handle_message(payload):
    """Valide et enregistre une mesure. Renvoie (mesure | None, message pour la console)."""
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, "refusé : JSON invalide"
    if not isinstance(data, dict):
        return None, "refusé : objet JSON attendu"
    serializer = DHT11serialize(data={"temperature": data.get("temperature"), "humidity": data.get("humidity")})
    if not serializer.is_valid():
        return None, f"refusé : {dict(serializer.errors)}"
    sample = serializer.save()
    where = f"incident #{sample.incident_id}" if sample.incident_id else "aucun incident"
    return sample, f"mesure #{sample.pk} enregistrée : {sample.temp} °C, {sample.hum} % ({where})"
