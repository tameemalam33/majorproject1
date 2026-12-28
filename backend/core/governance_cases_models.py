from django.db import models


class GovernanceCase(models.Model):
    class Category(models.TextChoices):
        SERVICE = "SERVICE", "Service complaint"
        SECURITY = "SECURITY", "Security incident"
        CLINICAL_SAFETY = "CLINICAL_SAFETY", "Clinical safety concern"

    class Priority(models.TextChoices):
        ROUTINE = "ROUTINE", "Routine"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        INVESTIGATING = "INVESTIGATING", "Investigating"
        AWAITING_ORGANIZATION = "AWAITING_ORGANIZATION", "Awaiting organization"
        ESCALATED = "ESCALATED", "Escalated for human review"
        RESOLVED = "RESOLVED", "Resolved"

    organization = models.ForeignKey("core.Organization", on_delete=models.PROTECT, null=True, blank=True)
    complaint = models.OneToOneField("core.PatientComplaint", on_delete=models.PROTECT, null=True, blank=True)
    opened_by = models.ForeignKey("core.User", related_name="opened_governance_cases", on_delete=models.PROTECT)
    reviewer = models.ForeignKey("core.User", related_name="assigned_governance_cases", on_delete=models.PROTECT, null=True, blank=True)
    category = models.CharField(max_length=20, choices=Category.choices)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.ROUTINE)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN)
    subject = models.CharField(max_length=150)
    description = models.TextField()
    review_key = models.CharField(max_length=80, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["status", "category", "-id"], name="platform_case_queue_idx")]
        constraints = [models.UniqueConstraint(
            fields=["review_key"], condition=~models.Q(review_key="") & ~models.Q(status="RESOLVED"),
            name="unique_unresolved_care_review",
        )]


class GovernanceCaseEvent(models.Model):
    class Kind(models.TextChoices):
        OPENED = "OPENED", "Opened"
        ASSIGNED = "ASSIGNED", "Reviewer assigned"
        CLASSIFIED = "CLASSIFIED", "Classification changed"
        INVESTIGATED = "INVESTIGATED", "Investigation updated"
        ORGANIZATION_REQUESTED = "ORGANIZATION_REQUESTED", "Organization response requested"
        ORGANIZATION_RESPONDED = "ORGANIZATION_RESPONDED", "Organization responded"
        ESCALATED = "ESCALATED", "Escalated for human review"
        RESOLVED = "RESOLVED", "Resolved"

    case = models.ForeignKey(GovernanceCase, on_delete=models.PROTECT, related_name="events")
    actor = models.ForeignKey("core.User", on_delete=models.PROTECT)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
