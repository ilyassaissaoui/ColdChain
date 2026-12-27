"""Consultation technique en lecture seule.

Les comptes et les seuils se gèrent dans l'application (section Administration) : le rôle y est obligatoire
et chaque modification y est journalisée. Ils sont donc retirés d'ici pour qu'aucun chemin ne contourne ces règles.
"""
from django.contrib import admin
from django.contrib.auth.models import Group, User
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from .models import Delivery, Dht11, EventLog

admin.site.unregister(User)
admin.site.unregister(Group)
admin.site.unregister(OutstandingToken)   # contient les jetons de connexion
admin.site.unregister(BlacklistedToken)


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Dht11)
class MeasurementAdmin(ReadOnlyAdmin):
    list_display = ["id", "dt", "temp", "hum", "sensor_ok", "incident"]


@admin.register(Delivery)
class DeliveryAdmin(ReadOnlyAdmin):
    list_display = ["event", "channel", "recipient", "address", "status", "created", "finished", "error"]
    list_filter = ["channel", "status"]
    search_fields = ["event", "recipient", "message"]


@admin.register(EventLog)
class EventLogAdmin(ReadOnlyAdmin):
    list_display = ["at", "actor", "kind", "target", "details"]
    list_filter = ["kind"]
    search_fields = ["actor", "target"]
