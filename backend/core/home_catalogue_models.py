from decimal import Decimal

from django.db import models
from django.db.models.functions import Lower


class HomeCareService(models.Model):
    class Role(models.TextChoices):
        DOCTOR = "DOCTOR", "Doctor"
        NURSE = "NURSE", "Nurse"

    organization = models.ForeignKey("core.Organization", on_delete=models.PROTECT, related_name="home_care_services")
    name = models.CharField(max_length=140)
    description = models.TextField()
    professional_role = models.CharField(max_length=8, choices=Role.choices)
    qualification_requirements = models.CharField(max_length=240, blank=True)
    duration_minutes = models.PositiveSmallIntegerField()
    operating_hours = models.JSONField()
    currency = models.CharField(max_length=3, default="INR")
    service_fee = models.DecimalField(max_digits=10, decimal_places=2)
    professional_fee = models.DecimalField(max_digits=10, decimal_places=2)
    additional_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    additional_fee_description = models.CharField(max_length=140, blank=True)
    recurring_eligible = models.BooleanField(default=False)
    requires_medication_order = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("organization_id", "name", "pk")
        constraints = [
            models.UniqueConstraint(Lower("name"), "organization", name="homecare_unique_service_name"),
            models.CheckConstraint(condition=models.Q(professional_role__in=("DOCTOR", "NURSE")), name="homecare_professional_role"),
            models.CheckConstraint(condition=models.Q(duration_minutes__range=(10, 720)), name="homecare_service_duration"),
            models.CheckConstraint(
                condition=models.Q(service_fee__gte=0, professional_fee__gte=0, additional_fee__gte=0),
                name="homecare_service_nonnegative_fees",
            ),
        ]


class HomeCareCoverage(models.Model):
    organization = models.ForeignKey("core.Organization", on_delete=models.PROTECT, related_name="home_care_coverage")
    locality = models.CharField(max_length=120)
    postal_code = models.CharField(max_length=20)
    travel_buffer_minutes = models.PositiveSmallIntegerField()
    travel_fee = models.DecimalField(max_digits=10, decimal_places=2)
    travel_notes = models.CharField(max_length=240, blank=True)
    is_active = models.BooleanField(default=False)

    class Meta:
        ordering = ("locality", "postal_code", "pk")
        constraints = [
            models.UniqueConstraint(Lower("locality"), "postal_code", "organization", name="homecare_unique_coverage_area"),
            models.CheckConstraint(condition=models.Q(travel_buffer_minutes__lte=240), name="homecare_travel_buffer_range"),
            models.CheckConstraint(condition=models.Q(travel_fee__gte=0), name="homecare_nonnegative_travel_fee"),
        ]


class HomeCareEligibility(models.Model):
    service = models.ForeignKey(HomeCareService, on_delete=models.PROTECT, related_name="staff_eligibilities")
    membership = models.ForeignKey("core.OrganizationMembership", on_delete=models.PROTECT, related_name="home_care_eligibilities")
    qualification_snapshot = models.CharField(max_length=200)
    requirements_snapshot = models.CharField(max_length=240, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("service", "membership"), name="homecare_unique_staff_eligibility"),
        ]
