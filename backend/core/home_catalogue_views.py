from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .clinical_services import log_audit_event
from .home_catalogue_models import HomeCareCoverage, HomeCareEligibility, HomeCareService
from .home_catalogue_serializers import CoverageInput, DiscoveryQuery, EligibilityInput, ServiceInput
from .home_catalogue_services import (
    eligible_home_care_memberships, estimate_for, normalized_locality, normalized_postal_code,
)
from .models import AuditLog, Organization, OrganizationMembership
from .organization_operations_services import active_membership, lock_approved_organization
from .roster_services import eligible_memberships, user_name
from .scheduling import lock_schedule_accounts
from .views import get_authenticated_organization_admin, invalid_clinical_payload


CONFIG_NOT_AVAILABLE = {"error": "Home Care configuration is unavailable."}
PROFESSIONAL_ROLES = HomeCareService.Role.values


def organization_data(organization):
    return {
        "id": organization.pk, "name": organization.name, "city": organization.city,
        "state": organization.state, "timezone": organization.scheduling_timezone,
    }


def service_data(service):
    return {**ServiceInput(service).data, "id": service.pk, "organization_id": service.organization_id}


def coverage_data(coverage):
    return {**CoverageInput(coverage).data, "id": coverage.pk, "organization_id": coverage.organization_id}


@api_view(["GET"])
@permission_classes([AllowAny])
def discover_home_care(request):
    query = DiscoveryQuery(data=request.query_params)
    if not query.is_valid():
        return invalid_clinical_payload(query)
    options = query.validated_data
    coverage = HomeCareCoverage.objects.filter(is_active=True)
    if options.get("locality"):
        coverage = coverage.filter(locality__icontains=normalized_locality(options["locality"]))
    if options.get("postal_code"):
        coverage = coverage.filter(postal_code__startswith=normalized_postal_code(options["postal_code"]))
    page = options["page"]
    base = HomeCareService.objects.filter(
        organization__verification_status=Organization.VerificationStatus.APPROVED,
        is_active=True,
    ).filter(Exists(coverage.filter(organization_id=OuterRef("organization_id"))))
    if options.get("service"):
        text = options["service"]
        base = base.filter(Q(name__icontains=text) | Q(description__icontains=text))
    if "service_id" in options:
        base = base.filter(pk=options["service_id"])
    base = base.select_related("organization").prefetch_related(
        Prefetch("organization__home_care_coverage", queryset=coverage[:100], to_attr="discovery_coverage"),
    )
    first = (page - 1) * 20
    rows = list(base.order_by("organization__name", "name", "pk")[first:first + 21])
    return Response({
        "services": [
            {
                **service_data(service), "organization": organization_data(service.organization),
                "coverage": [
                    {**coverage_data(area), "estimate": estimate_for(service, area)}
                    for area in service.organization.discovery_coverage
                ],
            }
            for service in rows[:20]
        ],
        "page": page, "has_more": len(rows) > 20,
    })


def verified_professionals(organization_id):
    return eligible_memberships(organization_id).filter(role__in=PROFESSIONAL_ROLES).select_related(
        "user", "user__doctor_profile", "user__nurse_profile",
    ).order_by("user__first_name", "user__last_name", "user_id")


def qualification_of(membership):
    if membership.role == HomeCareService.Role.DOCTOR:
        return membership.user.doctor_profile.qualification
    return membership.user.nurse_profile.qualification


def eligibility_data(entry, staff_id, *, eligible):
    return {
        "id": entry.pk, "service_id": entry.service_id, "staff_id": staff_id,
        "is_active": entry.is_active, "eligible": eligible,
    }


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def home_care_catalogue(request, organization_id):
    _actor, membership, error = get_authenticated_organization_admin(request, organization_id)
    if error is not None:
        return error
    services = list(HomeCareService.objects.filter(organization_id=organization_id))
    staff = list(verified_professionals(organization_id))
    staff_by_id = {member.pk: member for member in staff}
    by_service = {service.pk: service for service in services}
    entries = HomeCareEligibility.objects.filter(service__organization_id=organization_id).select_related("membership")

    def eligibility(entry):
        member = staff_by_id.get(entry.membership_id)
        service = by_service[entry.service_id]
        is_eligible = (
            entry.is_active and service.is_active and member is not None and member.role == service.professional_role
            and entry.qualification_snapshot == qualification_of(member)
            and entry.requirements_snapshot == service.qualification_requirements
        )
        return eligibility_data(entry, entry.membership.user_id, eligible=is_eligible)

    return Response({
        "organization": organization_data(membership.organization),
        "services": [service_data(service) for service in services],
        "coverage": [coverage_data(area) for area in HomeCareCoverage.objects.filter(organization_id=organization_id)],
        "staff": [
            {"id": member.user_id, "name": user_name(member.user), "role": member.role, "qualification": qualification_of(member)}
            for member in staff
        ],
        "eligibility": [eligibility(entry) for entry in entries],
    })


def lock_catalogue_admin(actor, organization_id, *participants):
    lock_schedule_accounts(actor.pk, *participants)
    organization = lock_approved_organization(organization_id)
    if organization is not None and active_membership(organization_id, actor).exists():
        return organization
    return None


def audit_configuration(request, actor, organization, subject):
    log_audit_event(
        AuditLog.Action.HOME_CARE_CONFIGURATION, actor=actor, request=request, organization=organization,
        target_model=type(subject).__name__, target_id=subject.pk,
    )


def save_catalogue_item(request, organization_id, item_id, *, model, serializer, label, presenter):
    actor, _, error = get_authenticated_organization_admin(request, organization_id)
    if error is not None:
        return error
    try:
        with transaction.atomic():
            organization = lock_catalogue_admin(actor, organization_id)
            if organization is None:
                return Response(CONFIG_NOT_AVAILABLE, status=403)
            items = model.objects.filter(organization=organization)
            item = None
            if item_id is not None:
                item = items.select_for_update().filter(pk=item_id).first()
                if item is None:
                    return Response({"error": "The configuration item is unavailable."}, status=404)
            fields = serializer(item, data=request.data, partial=item is not None)
            if not fields.is_valid():
                return invalid_clinical_payload(fields)
            if model is HomeCareService:
                currency = fields.validated_data.get("currency", item.currency if item else "INR")
                if items.exclude(pk=item_id).exclude(currency=currency).exists():
                    return Response({"error": "All services at an organization must use the same Home Care currency."}, status=409)
                if item and item.currency != currency and organization.home_care_coverage.exists():
                    return Response({"error": "Use the existing currency for configured travel charges."}, status=409)
            saved = fields.save(organization=organization)
            audit_configuration(request, actor, organization, saved)
    except IntegrityError:
        return Response({"error": "A configuration record already uses these details."}, status=409)
    return Response({label: presenter(saved)}, status=201 if item is None else 200)


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
def create_home_care_service(request, organization_id):
    return save_catalogue_item(
        request, organization_id, None, model=HomeCareService, serializer=ServiceInput, label="service", presenter=service_data,
    )


@never_cache
@api_view(["PATCH"])
@permission_classes([AllowAny])
def update_home_care_service(request, organization_id, item_id):
    return save_catalogue_item(
        request, organization_id, item_id, model=HomeCareService, serializer=ServiceInput, label="service", presenter=service_data,
    )


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
def create_home_care_coverage(request, organization_id):
    return save_catalogue_item(
        request, organization_id, None, model=HomeCareCoverage, serializer=CoverageInput, label="coverage", presenter=coverage_data,
    )


@never_cache
@api_view(["PATCH"])
@permission_classes([AllowAny])
def update_home_care_coverage(request, organization_id, item_id):
    return save_catalogue_item(
        request, organization_id, item_id, model=HomeCareCoverage, serializer=CoverageInput, label="coverage", presenter=coverage_data,
    )


@never_cache
@api_view(["PATCH"])
@permission_classes([AllowAny])
def update_home_care_eligibility(request, organization_id):
    actor, _, error = get_authenticated_organization_admin(request, organization_id)
    if error is not None:
        return error
    payload = EligibilityInput(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    values = payload.validated_data
    with transaction.atomic():
        organization = lock_catalogue_admin(actor, organization_id, values["staff_id"])
        if organization is None:
            return Response(CONFIG_NOT_AVAILABLE, status=403)
        service = HomeCareService.objects.filter(organization=organization, pk=values["service_id"]).first()
        if service is None:
            return Response({"error": "The service is unavailable."}, status=404)
        if values["is_active"]:
            membership = verified_professionals(organization_id).filter(
                user_id=values["staff_id"], role=service.professional_role,
            ).first()
            qualification = qualification_of(membership) if membership else ""
            if not qualification.strip():
                return Response({"error": "Select an active verified professional with the required role and credentials."}, status=409)
            entry, _ = HomeCareEligibility.objects.update_or_create(
                service=service, membership=membership,
                defaults={
                    "qualification_snapshot": qualification, "requirements_snapshot": service.qualification_requirements, "is_active": True,
                },
            )
        else:
            membership = OrganizationMembership.objects.filter(organization=organization, user_id=values["staff_id"]).first()
            entry = HomeCareEligibility.objects.filter(service=service, membership=membership).first()
            if entry is None:
                return Response({"error": "The professional approval is unavailable."}, status=404)
            entry.is_active = False
            entry.save(update_fields=["is_active"])
        audit_configuration(request, actor, organization, entry)
        eligible = eligible_home_care_memberships(service).filter(pk=entry.membership_id).exists()
    return Response({"eligibility": eligibility_data(entry, values["staff_id"], eligible=eligible)})
