from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0017_sprint5_platform_governance")]

    operations = [
        migrations.AddField(
            model_name="platformfeature",
            name="version",
            field=models.PositiveIntegerField(default=1),
        ),
    ]
