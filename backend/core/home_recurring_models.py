from django.db import models
from django.db.models import F, Q


class HomeCarePlan(models.Model):
    class Status(models.TextChoices):
        PROPOSED = "PROPOSED", "Awaiting patient consent"
        ACTIVE = "ACTIVE", "Active"
        PAUSED = "PAUSED", "Paused"
        CANCELLED = "CANCELLED", "Cancelled"
        COMPLETED = "COMPLETED", "Completed"

    source_visit = models.ForeignKey(
        "core.HomeCareVisit", on_delete=models.PROTECT, related_name="recurring_plans",
    )
    authorized_by = models.ForeignKey(
        "core.User", on_delete=models.PROTECT, related_name="authorized_home_care_plans",
    )
    start_date = models.DateField()
    end_date = models.DateField()
    timezone = models.CharField(max_length=64)
    weekdays = models.JSONField()
    visit_times = models.JSONField()
    estimate = models.JSONField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PROPOSED)
    consented_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-id",)
        indexes = [models.Index(fields=("status", "end_date"), name="home_plan_status_end")]
        constraints = [
            models.CheckConstraint(condition=Q(end_date__gte=F("start_date")), name="home_plan_valid_dates"),
            models.CheckConstraint(
                condition=~Q(status__in=("ACTIVE", "PAUSED")) | Q(consented_at__isnull=False),
                name="home_plan_active_consent",
            ),
            models.UniqueConstraint(
                fields=("source_visit",),
                condition=Q(status__in=("PROPOSED", "ACTIVE", "PAUSED")),
                name="home_plan_one_open_per_source",
            ),
        ]


class HomeCareOccurrence(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending generation"
        GENERATED = "GENERATED", "Visit requested"
        MISSED = "MISSED", "Preferred time elapsed"
        CANCELLED = "CANCELLED", "Cancelled"

    plan = models.ForeignKey(HomeCarePlan, on_delete=models.PROTECT, related_name="occurrences")
    planned_date = models.DateField()
    planned_time = models.TimeField()
    preferred_start = models.DateTimeField()
    next_check_at = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    visit = models.OneToOneField(
        "core.HomeCareVisit", on_delete=models.PROTECT, related_name="recurring_occurrence", null=True, blank=True,
    )
    block_reason = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ("preferred_start", "pk")
        indexes = [
            models.Index(fields=("status", "next_check_at"), name="home_occurrence_due"),
        ]
        constraints = [
            models.UniqueConstraint(fields=("plan", "planned_date", "planned_time"), name="home_occurrence_plan_slot"),
            models.CheckConstraint(
                condition=Q(status="GENERATED", visit__isnull=False)
                | (~Q(status="GENERATED") & Q(visit__isnull=True)),
                name="home_occurrence_generated_visit",
            ),
        ]
