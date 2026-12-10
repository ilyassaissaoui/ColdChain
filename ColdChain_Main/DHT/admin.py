from django.contrib import admin
from .models import Dht11, Duty, Settings


@admin.register(Settings)
class SettingsAdmin(admin.ModelAdmin):
    exclude = ["offset_minutes"]

    def has_add_permission(self, request):
        return not Settings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Duty)
class DutyAdmin(admin.ModelAdmin):
    list_display = ["level", "user"]
    readonly_fields = ["level"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Dht11)
class MeasurementAdmin(admin.ModelAdmin):
    list_display = ["id", "dt", "temp", "hum", "incident"]
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
    def has_add_permission(self, request):
        return False

from .models import Delivery


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = ["event", "channel", "recipient", "address", "status", "created", "finished", "error"]
    list_filter = ["channel", "status"]
    search_fields = ["event", "recipient", "message"]

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False
