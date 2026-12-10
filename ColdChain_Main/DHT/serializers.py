import math
from rest_framework import serializers
from .models import Dht11
from .services import ingest


class DHT11serialize(serializers.ModelSerializer):
    temperature = serializers.FloatField(source="temp")
    humidity = serializers.FloatField(source="hum", min_value=0, max_value=100)
    date = serializers.DateTimeField(source="dt", read_only=True)

    class Meta:
        model = Dht11
        fields = ["id", "temperature", "humidity", "date", "incident"]
        read_only_fields = ["incident"]

    def validate(self, data):
        if not all(map(math.isfinite, data.values())):
            raise serializers.ValidationError("Les mesures doivent être finies.")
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
