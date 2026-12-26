from django.db import migrations
from django.db.models import F


def forwards(apps, schema_editor):
    """Donne aux incidents déjà enregistrés un type et un début d'excursion, et un rôle aux superutilisateurs."""
    Incident = apps.get_model("DHT", "Incident")
    Duty = apps.get_model("DHT", "Duty")
    User = apps.get_model("auth", "User")
    Incident.objects.update(escalation_from=F("started"))
    Incident.objects.filter(cause__startswith="Humidité").update(kind="humidity")
    Incident.objects.exclude(kind="humidity").update(excursion_from=F("started"))
    for user in User.objects.filter(is_superuser=True, duty=None):
        Duty.objects.create(user=user, level=3)


class Migration(migrations.Migration):
    dependencies = [("DHT", "0005_roles_moteur_journal"), ("auth", "0012_alter_user_first_name_max_length")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
