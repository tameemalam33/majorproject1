from django.core.exceptions import PermissionDenied
from django.db import models


class OrganizationApplicationFollowup(models.Model):
    application = models.OneToOneField("core.OrganizationApplication", on_delete=models.PROTECT, related_name="followup")
    token_digest = models.CharField(max_length=64, unique=True, editable=False)
    expires_at = models.DateTimeField()
    clarification_request = models.TextField(blank=True)
    clarification_response = models.TextField(blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)


class CredentialReview(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Verification withdrawn"

    professional = models.OneToOneField("core.User", on_delete=models.PROTECT, related_name="credential_review")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    snapshot = models.JSONField(default=dict)
    reason = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    reviewer = models.ForeignKey("core.User", on_delete=models.PROTECT, null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)


class VerificationEvidenceQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionDenied("Verification evidence records are immutable.")

    def delete(self):
        raise PermissionDenied("Verification evidence records are retained for audit review.")

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False,
                    update_fields=None, unique_fields=None):
        if ignore_conflicts or update_conflicts:
            raise PermissionDenied("Verification evidence records are immutable.")
        return super().bulk_create(objs, batch_size=batch_size, ignore_conflicts=False)


class VerificationEvidence(models.Model):
    application = models.ForeignKey(
        "core.OrganizationApplication", on_delete=models.PROTECT, related_name="verification_evidence", null=True, blank=True,
    )
    credential = models.ForeignKey(
        CredentialReview, on_delete=models.PROTECT, related_name="verification_evidence", null=True, blank=True,
    )
    storage_path = models.CharField(max_length=160, unique=True, editable=False)
    content_type = models.CharField(max_length=40, editable=False)
    size_bytes = models.PositiveIntegerField(editable=False)
    sha256_digest = models.CharField(max_length=64, editable=False, default="")
    content_bytes = models.BinaryField(editable=False, null=True)
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    objects = VerificationEvidenceQuerySet.as_manager()

    class Meta:
        constraints = [models.CheckConstraint(
            condition=models.Q(application__isnull=False, credential__isnull=True)
            | models.Q(application__isnull=True, credential__isnull=False), name="verification_evidence_one_subject",
        )]

    def save(self, **kwargs):
        if not self._state.adding or kwargs.get("force_update") or kwargs.get("update_fields"):
            raise PermissionDenied("Verification evidence records are immutable.")
        kwargs["force_insert"] = True
        return super().save(**kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Verification evidence records are retained for audit review.")


class VerificationDecisionQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionDenied("Verification decisions are append-only.")

    def delete(self):
        raise PermissionDenied("Verification decisions are append-only.")

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False,
                    update_fields=None, unique_fields=None):
        if ignore_conflicts or update_conflicts:
            raise PermissionDenied("Verification decisions are append-only.")
        return super().bulk_create(objs, batch_size=batch_size, ignore_conflicts=False)


class VerificationDecision(models.Model):
    class Kind(models.TextChoices):
        ORGANIZATION = "ORGANIZATION", "Organization verification"
        PROFESSIONAL = "PROFESSIONAL", "Professional verification"

    application = models.ForeignKey(
        "core.OrganizationApplication", on_delete=models.PROTECT, null=True, blank=True,
        related_name="verification_decisions",
    )
    credential = models.ForeignKey(
        CredentialReview, on_delete=models.PROTECT, null=True, blank=True,
        related_name="decision_history",
    )
    reviewer = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="verification_decisions")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    decision = models.CharField(max_length=20)
    reason = models.CharField(max_length=2000, blank=True)
    version = models.PositiveIntegerField()
    snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = VerificationDecisionQuerySet.as_manager()

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [models.CheckConstraint(
            condition=models.Q(application__isnull=False, credential__isnull=True)
            | models.Q(application__isnull=True, credential__isnull=False),
            name="verification_decision_one_subject",
        )]

    def save(self, **kwargs):
        if not self._state.adding or kwargs.get("force_update") or kwargs.get("update_fields"):
            raise PermissionDenied("Verification decisions are append-only.")
        kwargs["force_insert"] = True
        return super().save(**kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Verification decisions are append-only.")
