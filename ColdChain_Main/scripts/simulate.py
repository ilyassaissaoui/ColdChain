"""Simulateur de capteur : même JSON que le NodeMCU ({"temperature":..,"humidity":..}).

    python scripts/simulate.py 5 52                       # HTTP  -> POST /post/
    python scripts/simulate.py 5 52 --mqtt                # MQTT  -> Mosquitto -> mqtt_subscriber
    python scripts/simulate.py 5 52 --url https://VOTRE_NOM.pythonanywhere.com/post/
"""
import argparse
import json
import os
from urllib.request import Request, urlopen

parser = argparse.ArgumentParser()
parser.add_argument("temperature", type=float)
parser.add_argument("humidity", type=float)
parser.add_argument("--url", default="http://127.0.0.1:8000/post/")
parser.add_argument("--mqtt", action="store_true", help="publier sur MQTT au lieu d'un POST HTTP")
parser.add_argument("--host", default="127.0.0.1", help="adresse du broker MQTT")
parser.add_argument("--port", type=int, default=1883)
parser.add_argument("--topic", default="sensors/sim-001/dht11")
args = parser.parse_args()
payload = json.dumps({"temperature": args.temperature, "humidity": args.humidity})

if args.mqtt:
    import paho.mqtt.publish as publish
    publish.single(args.topic, payload, qos=1, hostname=args.host, port=args.port)
    print(f"publié sur {args.host}:{args.port} {args.topic} : {payload}")
else:
    headers = {"Content-Type": "application/json", "X-Sensor-Key": os.getenv("COLD_SENSOR_KEY", "tp-local")}
    with urlopen(Request(args.url, data=payload.encode(), headers=headers), timeout=10) as response:
        print(response.status, response.read().decode())
