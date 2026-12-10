import paho.mqtt.client as mqtt
from django.conf import settings
from django.core.management.base import BaseCommand

from DHT.mqtt import handle_message


class Command(BaseCommand):
    help = "Écoute le broker MQTT (Mosquitto) et enregistre chaque mesure reçue."

    def handle(self, **options):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="coldchain-django")

        def on_connect(client, userdata, flags, reason_code, properties):
            if reason_code == 0:
                client.subscribe(settings.MQTT_TOPIC, qos=1)
                self.stdout.write(f"MQTT connecté • abonné à {settings.MQTT_TOPIC}")
            else:
                self.stderr.write(f"Connexion MQTT refusée : {reason_code}")

        def on_message(client, userdata, message):
            _, text = handle_message(message.payload)
            self.stdout.write(f"{message.topic} → {text}")

        def on_connect_fail(client, userdata):
            self.stderr.write("Broker injoignable : Mosquitto est-il démarré (port 1883) ? Nouvelle tentative…")

        client.on_connect = on_connect
        client.on_connect_fail = on_connect_fail
        client.on_message = on_message
        self.stdout.write(f"Connexion au broker {settings.MQTT_HOST}:{settings.MQTT_PORT} …")
        # retry_first_connection : si Mosquitto démarre après Django, on réessaie au lieu de planter.
        client.connect_async(settings.MQTT_HOST, settings.MQTT_PORT, keepalive=60)
        try:
            client.loop_forever(retry_first_connection=True)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                client.disconnect()
            except Exception:  # déjà déconnecté
                pass
