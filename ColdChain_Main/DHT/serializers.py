import math
from rest_framework import serializers
from .models import Dht11
from .services import ingest


class DHT11serialize(serializers.ModelSerializer):
    temperature = serializers.FloatField(source="temp", allow_null=True, required=False)
    humidity = serializers.FloatField(source="hum", min_value=0, max_value=100, allow_null=True, required=False)
    sensor_ok = serializers.BooleanField(default=True)
    device_id = serializers.CharField(max_length=60, default="", write_only=True, allow_blank=True)
    firmware = serializers.CharField(max_length=20, default="", write_only=True, allow_blank=True)
    date = serializers.DateTimeField(source="dt", read_only=True)

    class Meta:
        model = Dht11
        fields = ["id", "temperature", "humidity", "sensor_ok", "device_id", "firmware", "date", "incident"]
        read_only_fields = ["incident"]

    def validate(self, data):
        if not data["sensor_ok"]:   # lecture invalide signalée par le nœud : les valeurs ne comptent pas
            return {**data, "temp": None, "hum": None}
        for name, source in (("temperature", "temp"), ("humidity", "hum")):
            if data.get(source) is None:
                raise serializers.ValidationError({name: "Mesure obligatoire quand sensor_ok est vrai."})
            if not math.isfinite(data[source]):
                raise serializers.ValidationError({name: "La mesure doit être finie."})
        return data

    def create(self, validated_data):
        return ingest(**validated_data)


class LegacySerializer(DHT11serialize):
    def to_internal_value(self, data):
        if not hasattr(data, "get"):
            raise serializers.ValidationError("Objet JSON attendu.")
        return super().to_internal_value({"temperature": data.get("temp"), "humidity": data.get("hum")})

    def to_representation(self, instance):
        return {"id": instance.pk, "temp": instance.temp, "hum": instance.hum, "dt": instance.dt}
