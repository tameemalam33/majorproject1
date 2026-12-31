from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0023_community_and_public_reviews"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="publichealthcarereview",
            index=models.Index(fields=["doctor", "status"], name="pubreview_doct_status_idx"),
        ),
        migrations.AddIndex(
            model_name="publichealthcarereview",
            index=models.Index(fields=["nurse", "status"], name="pubreview_nurse_status_idx"),
        ),
        migrations.AddIndex(
            model_name="publichealthcarereview",
            index=models.Index(fields=["organization", "status"], name="pubreview_org_status_idx"),
        ),
    ]
