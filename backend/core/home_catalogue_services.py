from datetime import time, timedelta

from django.db.models import F, Q
from django.utils import timezone

from .home_catalogue_models import HomeCareCoverage, HomeCareService
from .models import Organization
from .roster_services import eligible_memberships
from .scheduling import local_instant, organization_zone


def normalized_locality(value):
    return " ".join(value.split())


def normalized_postal_code(value):
    return "".join(value.split()).upper()


def coverage_for_address(organization_id, locality, postal_code):
    return HomeCareCoverage.objects.filter(
        organization_id=organization_id, organization__verification_status=Organization.VerificationStatus.APPROVED,
        is_active=True, locality__iexact=normalized_locality(locality), postal_code=normalized_postal_code(postal_code),
    ).first()


def estimate_for(service, coverage):
    amounts = {
        "service_fee": service.service_fee, "professional_fee": service.professional_fee,
        "travel_fee": coverage.travel_fee, "additional_fee": service.additional_fee,
    }
    return {
        "currency": service.currency,
        **{name: format(amount, ".2f") for name, amount in amounts.items()},
        "total": format(sum(amounts.values()), ".2f"),
    }


def eligible_home_care_memberships_for(organization_id, service_id):
    registered_qualification = Q(
        role=HomeCareService.Role.DOCTOR,
        home_care_eligibilities__qualification_snapshot=F("user__doctor_profile__qualification"),
    ) | Q(
        role=HomeCareService.Role.NURSE,
        home_care_eligibilities__qualification_snapshot=F("user__nurse_profile__qualification"),
    )
    return eligible_memberships(organization_id).filter(
        registered_qualification,
        home_care_eligibilities__service_id=service_id,
        home_care_eligibilities__service__is_active=True, home_care_eligibilities__is_active=True,
        home_care_eligibilities__service__professional_role=F("role"),
        home_care_eligibilities__requirements_snapshot=F("home_care_eligibilities__service__qualification_requirements"),
    )


def eligible_home_care_memberships(service):
    return eligible_home_care_memberships_for(service.organization_id, service.pk)


def service_is_open(service, start, end):
    """Require a whole reservation inside a published wall-clock window."""
    if not service.is_active or timezone.is_naive(start) or timezone.is_naive(end) or end <= start:
        return False
    zone = organization_zone(service.organization)
    day = start.astimezone(zone).date()
    for window in service.operating_hours.get(str(day.weekday()), []):
        first = local_instant(day, time.fromisoformat(window["start"]), zone)
        last = (
            local_instant(day + timedelta(days=1), time.min, zone) if window["end"] == "24:00"
            else local_instant(day, time.fromisoformat(window["end"]), zone)
        )
        if first is not None and last is not None and first <= start < end <= last:
            return True
    return False
