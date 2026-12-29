from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0021_patientfavorite")]

    operations = [
        migrations.AddIndex(
            model_name="organization",
            index=models.Index(fields=["verification_status", "city"], name="org_public_city_idx"),
        ),
        migrations.AddIndex(
            model_name="organization",
            index=models.Index(fields=["verification_status", "latitude", "longitude"], name="org_public_geo_idx"),
        ),
        migrations.AddIndex(
            model_name="organizationmembership",
            index=models.Index(fields=["user", "role", "is_active"], name="membership_public_idx"),
        ),
        migrations.AddIndex(
            model_name="appointment",
            index=models.Index(fields=["doctor", "status", "scheduled_start"], name="appointment_doctor_slots"),
        ),
    ]
