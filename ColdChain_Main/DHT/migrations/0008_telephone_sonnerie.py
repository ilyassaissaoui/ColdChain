from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("DHT", "0007_conversation_par_incident")]

    operations = [migrations.AddField(model_name="device", name="rings", field=models.BooleanField(default=False))]
