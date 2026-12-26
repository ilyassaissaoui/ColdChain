"""Simulateur de capteur : même JSON que le NodeMCU ({"temperature":..,"humidity":..}).

    python scripts/simulate.py 5 52                       # HTTP  -> POST /post/
    python scripts/simulate.py 5 52 --mqtt                # MQTT  -> Mosquitto -> mqtt_subscriber
    python scripts/simulate.py 5 52 --toutes 60           # une mesure par minute autour de 5 °C, jusqu'à Ctrl+C
    python scripts/simulate.py --panne                    # lecture invalide (sensor_ok = false)
    python scripts/simulate.py 5 52 --url https://VOTRE_NOM.pythonanywhere.com/post/
"""
import argparse
import json
import os
import random
import time
from urllib.request import Request, urlopen

parser = argparse.ArgumentParser()
parser.add_argument("temperature", type=float, nargs="?")
parser.add_argument("humidity", type=float, nargs="?")
parser.add_argument("--url", default="http://127.0.0.1:8000/post/")
parser.add_argument("--panne", action="store_true", help="simuler un capteur défaillant")
parser.add_argument("--toutes", type=float, metavar="SECONDES", help="répéter l'envoi, avec de petites variations")
parser.add_argument("--mqtt", action="store_true", help="publier sur MQTT au lieu d'un POST HTTP")
parser.add_argument("--host", default="127.0.0.1", help="adresse du broker MQTT")
parser.add_argument("--port", type=int, default=1883)
parser.add_argument("--topic", default="sensors/sim-001/dht11")
args = parser.parse_args()
if not args.panne and (args.temperature is None or args.humidity is None):
    parser.error("indiquer la température et l'humidité, ou --panne")


def send(temperature, humidity):
    payload = json.dumps({"device_id": "SIMULATEUR", "firmware": "sim", "sensor_ok": not args.panne,
                          "temperature": None if args.panne else temperature,
                          "humidity": None if args.panne else humidity})
    if args.mqtt:
        import paho.mqtt.publish as publish
        publish.single(args.topic, payload, qos=1, hostname=args.host, port=args.port)
        print(f"publié sur {args.host}:{args.port} {args.topic} : {payload}", flush=True)
    else:
        headers = {"Content-Type": "application/json", "X-Sensor-Key": os.getenv("COLD_SENSOR_KEY", "tp-local")}
        with urlopen(Request(args.url, data=payload.encode(), headers=headers), timeout=10) as response:
            print(response.status, response.read().decode(), flush=True)


if not args.toutes:
    send(args.temperature, args.humidity)
else:
    try:
        while True:
            try:
                send(*(None, None) if args.panne else (round(args.temperature + random.uniform(-.4, .4), 1),
                                                       round(args.humidity + random.uniform(-2, 2))))
            except OSError as error:   # serveur arrêté ou en redémarrage : on continue
                print("envoi impossible :", error, flush=True)
            time.sleep(max(1, args.toutes))
    except KeyboardInterrupt:
        print("Simulation arrêtée.")
