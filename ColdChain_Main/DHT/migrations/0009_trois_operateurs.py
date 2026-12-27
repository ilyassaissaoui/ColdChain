from django.db import migrations, models


def three_operators(apps, schema_editor):
    """L'administrateur passe du niveau 3 au niveau 4, et les trois places d'opérateur sont attribuées dans l'ordre."""
    Duty, Alert = apps.get_model("DHT", "Duty"), apps.get_model("DHT", "Alert")
    Duty.objects.filter(level=3).update(level=4)
    Alert.objects.filter(level=3).update(level=4)
    places, waiting = {}, []
    for duty in Duty.objects.filter(level__lt=4, user__is_active=True).select_related("user").order_by("level", "pk"):
        if duty.level in places:
            waiting.append(duty)
        else:
            places[duty.level] = duty
    for duty in waiting:
        free = next((n for n in (1, 2, 3) if n not in places), None)
        if free:
            duty.level = free
            duty.save(update_fields=["level"])
            places[free] = duty
        else:   # plus de place : compte désactivé, jamais supprimé ; l'administrateur peut le réactiver
            duty.user.is_active = False
            duty.user.save(update_fields=["is_active"])
            print(f"\n    Compte désactivé (déjà trois opérateurs) : {duty.user.username}")


def back(apps, schema_editor):
    apps.get_model("DHT", "Duty").objects.filter(level=4).update(level=3)


class Migration(migrations.Migration):
    dependencies = [("DHT", "0008_telephone_sonnerie")]

    operations = [
        migrations.AlterField("duty", "level", models.PositiveSmallIntegerField(
            choices=[(1, "Opérateur 1"), (2, "Opérateur 2"), (3, "Opérateur 3"), (4, "Administrateur")])),
        migrations.RunPython(three_operators, back),
        # Les prises en charge passées restent lisibles dans les interventions et dans le journal.
        migrations.RemoveField("incident", "acked_at"),
        migrations.RemoveField("incident", "acked_by"),
        migrations.RemoveField("incident", "escalation_from"),
        migrations.RemoveField("alert", "acked_at"),
        migrations.RemoveField("alert", "ack_note"),
        # Anciens jetons de l'application, remplacés par des JWT.
        migrations.RunSQL("DROP TABLE IF EXISTS authtoken_token", migrations.RunSQL.noop),
    ]
