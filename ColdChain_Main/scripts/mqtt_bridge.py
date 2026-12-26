"""Pont MQTT -> HTTP(S) : relie le TP MQTT (Mosquitto) à l'application hébergée.

    ESP8266 --MQTT--> Mosquitto (PC) --> mqtt_bridge.py --HTTPS POST--> PythonAnywhere --> SQLite

Ce script n'a pas besoin de Django : seulement  pip install paho-mqtt

    python scripts/mqtt_bridge.py --url https://VOTRE_NOM.pythonanywhere.com/post/ --key VOTRE_COLD_SENSOR_KEY

La clé peut aussi venir de la variable d'environnement COLD_SENSOR_KEY.
Une mesure est vérifiée ici (JSON, nombres finis, humidité 0-100) puis envoyée UNE fois :
si le capteur publie en MQTT, il ne doit pas aussi poster en HTTP, sinon la mesure serait enregistrée deux fois.
"""
import argparse
import json
import math
import os
import time
import urllib.error
import urllib.request

RETRY_DELAYS = (2, 5, 10)   # secondes entre deux essais si le serveur est injoignable


def parse(payload):
    """Renvoie (mesure | None, erreur | None)."""
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, "JSON invalide"
    if not isinstance(data, dict):
        return None, "objet JSON attendu"
    values = {name: data[name] for name in ("device_id", "firmware") if isinstance(data.get(name), str)}
    if data.get("sensor_ok") is False:   # lecture invalide signalée par le nœud : à transmettre, pas à ignorer
        return {**values, "sensor_ok": False, "temperature": None, "humidity": None}, None
    for name in ("temperature", "humidity"):
        value = data.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return None, f"« {name} » doit être un nombre"
        values[name] = float(value)
    if not 0 <= values["humidity"] <= 100:
        return None, "humidité hors de 0-100 %"
    return values, None


def forward(values, url, key, sleep=time.sleep):
    """POST vers l'application. Retente si le serveur est injoignable (réseau, 5xx), jamais sur une erreur 4xx."""
    body = json.dumps(values).encode()
    headers = {"Content-Type": "application/json", "X-Sensor-Key": key}
    for attempt, delay in enumerate((0,) + RETRY_DELAYS, start=1):
        sleep(delay)
        try:
            request = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(request, timeout=15) as response:
                return True, f"HTTP {response.status}"
        except urllib.error.HTTPError as error:
            if error.code < 500:
                return False, f"refusé par le serveur : HTTP {error.code} (clé capteur ? URL ?)"
            reason = f"HTTP {error.code}"
        except OSError as error:
            reason = type(error).__name__
        print(f"  essai {attempt} échoué ({reason})", flush=True)
    return False, "PERDUE : serveur injoignable après plusieurs essais"


def main():
    import paho.mqtt.client as mqtt

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True, help="adresse du POST, ex. https://nom.pythonanywhere.com/post/")
    parser.add_argument("--key", default=os.getenv("COLD_SENSOR_KEY", ""), help="clé capteur (X-Sensor-Key)")
    parser.add_argument("--host", default="127.0.0.1", help="adresse du broker Mosquitto")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--topic", default="sensors/+/dht11")
    args = parser.parse_args()
    if not args.key:
        parser.error("clé capteur manquante (--key ou variable COLD_SENSOR_KEY)")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="coldchain-bridge")

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            client.subscribe(args.topic, qos=1)
            print(f"Pont actif • {args.host}:{args.port} {args.topic}  →  {args.url}", flush=True)
        else:
            print(f"Connexion MQTT refusée : {reason_code}", flush=True)

    def on_connect_fail(client, userdata):
        print("Broker injoignable : Mosquitto est-il démarré (port 1883) ? Nouvelle tentative…", flush=True)

    def on_message(client, userdata, message):
        values, error = parse(message.payload)
        if error:
            print(f"{message.topic} → refusé ({error})", flush=True)
            return
        ok, text = forward(values, args.url, args.key)
        print(f"{message.topic} → {values['temperature']} °C, {values['humidity']} % → {'OK' if ok else 'ÉCHEC'} {text}",
              flush=True)

    client.on_connect, client.on_connect_fail, client.on_message = on_connect, on_connect_fail, on_message
    client.connect_async(args.host, args.port, keepalive=60)
    try:
        client.loop_forever(retry_first_connection=True)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            client.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    main()
