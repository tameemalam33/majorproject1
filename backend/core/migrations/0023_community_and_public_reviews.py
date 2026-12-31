import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("core", "0022_public_discovery_indexes"),
    ]

    operations = [
        migrations.AddField(
            model_name="nurseprofile", name="public_profile_visible",
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name="healthcarestory", name="organization",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name="healthcare_stories", to="core.organization"),
        ),
        migrations.CreateModel(
            name="CommunityReaction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("story", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reactions", to="core.healthcarestory")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="community_reactions", to=settings.AUTH_USER_MODEL)),
            ],
            options={"indexes": [models.Index(fields=["story", "created_at"], name="community_reaction_story_idx")]},
        ),
        migrations.CreateModel(
            name="CommunityComment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("body", models.CharField(max_length=2000)), ("is_active", models.BooleanField(default=True)),
                ("moderation_reason", models.CharField(blank=True, max_length=1000)),
                ("created_at", models.DateTimeField(auto_now_add=True)), ("updated_at", models.DateTimeField(auto_now=True)),
                ("author", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="community_comments", to=settings.AUTH_USER_MODEL)),
                ("moderated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="moderated_community_comments", to=settings.AUTH_USER_MODEL)),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="replies", to="core.communitycomment")),
                ("story", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="community_comments", to="core.healthcarestory")),
            ],
            options={"ordering": ("created_at", "id"), "indexes": [models.Index(fields=["story", "is_active", "created_at"], name="community_comment_story_idx")]},
        ),
        migrations.CreateModel(
            name="CommunityBookmark",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("story", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="bookmarks", to="core.healthcarestory")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="community_bookmarks", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="CommunityReport",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reason", models.CharField(choices=[("PRIVACY", "Possible privacy disclosure"), ("MEDICAL_MISINFORMATION", "Potential medical misinformation"), ("HARASSMENT", "Harassment or abuse"), ("SPAM", "Spam or misleading content"), ("OTHER", "Other concern")], max_length=32)),
                ("details", models.CharField(blank=True, max_length=1200)),
                ("status", models.CharField(choices=[("OPEN", "Open"), ("DISMISSED", "Dismissed"), ("ACTIONED", "Actioned")], default="OPEN", max_length=12)),
                ("moderation_reason", models.CharField(blank=True, max_length=1200)),
                ("created_at", models.DateTimeField(auto_now_add=True)), ("updated_at", models.DateTimeField(auto_now=True)),
                ("comment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="reports", to="core.communitycomment")),
                ("moderator", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_community_reports", to=settings.AUTH_USER_MODEL)),
                ("reporter", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="community_reports", to=settings.AUTH_USER_MODEL)),
                ("story", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="reports", to="core.healthcarestory")),
            ],
            options={"indexes": [models.Index(fields=["status", "created_at"], name="community_report_queue_idx")]},
        ),
        migrations.CreateModel(
            name="PublicHealthcareReview",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("rating", models.PositiveSmallIntegerField()), ("body", models.CharField(blank=True, max_length=2000)),
                ("public_consent_confirmed", models.BooleanField(default=False)),
                ("status", models.CharField(choices=[("PENDING_REVIEW", "Pending review"), ("PUBLISHED", "Published"), ("REJECTED", "Rejected"), ("HIDDEN", "Hidden")], default="PENDING_REVIEW", max_length=20)),
                ("moderation_reason", models.CharField(blank=True, max_length=1200)),
                ("created_at", models.DateTimeField(auto_now_add=True)), ("updated_at", models.DateTimeField(auto_now=True)),
                ("appointment", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="public_reviews", to="core.appointment")),
                ("doctor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="public_reviews", to="core.doctorprofile")),
                ("moderated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="moderated_public_reviews", to=settings.AUTH_USER_MODEL)),
                ("nurse", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="public_reviews", to="core.nurseprofile")),
                ("organization", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="public_reviews", to="core.organization")),
                ("patient", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="public_healthcare_reviews", to=settings.AUTH_USER_MODEL)),
            ],
            options={"indexes": [models.Index(fields=["status", "created_at"], name="review_moderation_queue_idx")]},
        ),
        migrations.AddConstraint(model_name="communityreaction", constraint=models.UniqueConstraint(fields=("story", "user"), name="community_story_user_reaction")),
        migrations.AddConstraint(model_name="communitybookmark", constraint=models.UniqueConstraint(fields=("story", "user"), name="community_story_user_bookmark")),
        migrations.AddConstraint(model_name="communityreport", constraint=models.CheckConstraint(condition=models.Q(models.Q(("comment__isnull", True), ("story__isnull", False)), models.Q(("comment__isnull", False), ("story__isnull", True)), _connector="OR"), name="community_report_one_target")),
        migrations.AddConstraint(model_name="publichealthcarereview", constraint=models.CheckConstraint(condition=models.Q(models.Q(("doctor__isnull", False), ("nurse__isnull", True), ("organization__isnull", True)), models.Q(("doctor__isnull", True), ("nurse__isnull", False), ("organization__isnull", True)), models.Q(("doctor__isnull", True), ("nurse__isnull", True), ("organization__isnull", False)), _connector="OR"), name="public_review_one_target")),
        migrations.AddConstraint(model_name="publichealthcarereview", constraint=models.CheckConstraint(condition=models.Q(("rating__range", (1, 5))), name="public_review_rating_range")),
        migrations.AddConstraint(model_name="publichealthcarereview", constraint=models.UniqueConstraint(condition=models.Q(("doctor__isnull", False)), fields=("appointment", "doctor"), name="review_appt_doctor_unique")),
        migrations.AddConstraint(model_name="publichealthcarereview", constraint=models.UniqueConstraint(condition=models.Q(("nurse__isnull", False)), fields=("appointment", "nurse"), name="review_appt_nurse_unique")),
        migrations.AddConstraint(model_name="publichealthcarereview", constraint=models.UniqueConstraint(condition=models.Q(("organization__isnull", False)), fields=("appointment", "organization"), name="review_appt_org_unique")),
    ]
