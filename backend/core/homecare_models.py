from django.db import models


class HomeCareVisit(models.Model):
    class State(models.TextChoices):
        REQUESTED = "REQUESTED", "Requested"
        UNDER_ASSESSMENT = "UNDER_ASSESSMENT", "Under assessment"
        CLARIFICATION = "CLARIFICATION", "Awaiting clarification"
        REJECTED = "REJECTED", "Rejected"
        AWAITING_ASSIGNMENT = "AWAITING_ASSIGNMENT", "Awaiting assignment"
        AWAITING_PROFESSIONAL = "AWAITING_PROFESSIONAL", "Awaiting professional acceptance"
        AWAITING_PATIENT = "AWAITING_PATIENT", "Awaiting patient confirmation"
        SCHEDULED = "SCHEDULED", "Scheduled"
        EN_ROUTE = "EN_ROUTE", "En route"
        ARRIVED = "ARRIVED", "Arrived"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        MISSED = "MISSED", "Missed"

    patient = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="home_care_visits")
    organization = models.ForeignKey("core.Organization", on_delete=models.PROTECT, related_name="home_care_visits")
    service = models.ForeignKey("core.HomeCareService", on_delete=models.PROTECT, related_name="visits")
    coverage = models.ForeignKey("core.HomeCareCoverage", on_delete=models.PROTECT, related_name="visits")
    assessor = models.ForeignKey("core.User", on_delete=models.PROTECT, null=True, blank=True, related_name="home_care_assessments")
    current_assignment = models.ForeignKey(
        "core.HomeCareAssignment", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )
    clinical_appointment = models.OneToOneField(
        "core.Appointment", on_delete=models.PROTECT, null=True, blank=True, related_name="home_care_visit",
    )
    medication_order = models.OneToOneField(
        "core.MedicationOrder", on_delete=models.PROTECT, null=True, blank=True, related_name="authorized_home_care_visit",
    )
    patient_name = models.CharField(max_length=150)
    patient_age = models.PositiveSmallIntegerField()
    patient_gender = models.CharField(max_length=30)
    contact_phone = models.CharField(max_length=24)
    address = models.CharField(max_length=350)
    locality = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=20)
    reason = models.TextField()
    preferred_start = models.DateTimeField()
    recurring_requested = models.BooleanField(default=False)
    state = models.CharField(max_length=24, choices=State.choices, default=State.REQUESTED)
    version = models.PositiveIntegerField(default=1)
    requested_estimate = models.JSONField(default=dict)
    assessment_notes = models.TextField(blank=True)
    clinical_instructions = models.TextField(blank=True)
    authorization_until = models.DateField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    identity_attempts = models.PositiveSmallIntegerField(default=0)
    identity_confirmed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["organization", "state", "-created_at"], name="home_visit_org_state_idx"),
            models.Index(fields=["patient", "-created_at"], name="home_visit_patient_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(patient_age__lte=120), name="home_visit_valid_patient_age"),
        ]


class HomeCareAssignment(models.Model):
    class Status(models.TextChoices):
        PROPOSED = "PROPOSED", "Proposed"
        ACCEPTED = "ACCEPTED", "Accepted by professional"
        CONFIRMED = "CONFIRMED", "Confirmed by patient"
        DECLINED = "DECLINED", "Declined"
        EXPIRED = "EXPIRED", "Expired"
        SUPERSEDED = "SUPERSEDED", "Replaced"
        CANCELLED = "CANCELLED", "Cancelled"

    visit = models.ForeignKey("core.HomeCareVisit", on_delete=models.PROTECT, related_name="assignment_history")
    professional = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="home_care_assignments")
    proposed_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="home_care_proposals")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    timezone = models.CharField(max_length=64)
    travel_buffer_minutes = models.PositiveSmallIntegerField(default=0)
    blocked_from = models.DateTimeField()
    blocked_until = models.DateTimeField()
    estimate = models.JSONField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PROPOSED)
    accepted_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    reminder_processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["professional", "blocked_from"], name="home_assignment_staff_idx"),
            models.Index(fields=["status", "expires_at"], name="home_assignment_expiry_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ends_at__gt=models.F("starts_at"), blocked_from__lte=models.F("starts_at"),
                                   blocked_until__gte=models.F("ends_at")),
                name="home_assignment_ordered_interval",
            ),
            models.UniqueConstraint(
                fields=["visit"], condition=models.Q(status__in=["PROPOSED", "ACCEPTED", "CONFIRMED"]),
                name="home_one_active_assignment",
            ),
        ]


class HomeCareClarification(models.Model):
    visit = models.ForeignKey("core.HomeCareVisit", on_delete=models.PROTECT, related_name="clarifications")
    actor = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
