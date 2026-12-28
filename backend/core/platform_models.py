from django.db import models


class PlatformPermission(models.TextChoices):
    OWNER = "OWNER", "Platform owner"
    VERIFICATION = "VERIFICATION", "Organization and professional verification"
    ACCOUNTS = "ACCOUNTS", "Account management"
    MODERATION = "MODERATION", "Content moderation"
    CASES = "CASES", "Complaints and support"
    AUDIT = "AUDIT", "Security and audit"
    SETTINGS = "SETTINGS", "Platform settings"
    ANALYTICS = "ANALYTICS", "Operational oversight and analytics"


class PlatformGrant(models.Model):
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="platform_grants")
    permission = models.CharField(max_length=20, choices=PlatformPermission.choices)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("user", "permission"), name="platform_unique_permission")]


class PlatformSettings(models.Model):
    # The singleton also serializes platform permission changes.
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    version = models.PositiveIntegerField(default=1)
    maintenance_enabled = models.BooleanField(default=False)
    maintenance_message = models.CharField(max_length=240, blank=True)
    maintenance_start = models.DateTimeField(null=True, blank=True)
    maintenance_end = models.DateTimeField(null=True, blank=True)
    blocked_operations = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="platform_settings_singleton")]


class PlatformFeature(models.Model):
    key = models.CharField(max_length=40)
    organization = models.ForeignKey("core.Organization", null=True, blank=True, on_delete=models.PROTECT)
    enabled = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("key", "organization"), nulls_distinct=False, name="platform_unique_feature_scope"),
        ]


class PlatformAnnouncement(models.Model):
    title = models.CharField(max_length=160)
    message = models.TextField(max_length=3000)
    audience = models.CharField(max_length=25)
    publish_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    author = models.ForeignKey("core.User", on_delete=models.PROTECT)

    class Meta:
        ordering = ("-publish_at", "-pk")


class PlatformAnnouncementRead(models.Model):
    announcement = models.ForeignKey(PlatformAnnouncement, on_delete=models.CASCADE)
    user = models.ForeignKey("core.User", on_delete=models.CASCADE)
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("announcement", "user"), name="platform_unique_announcement_read")]


class PlatformServiceCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)
