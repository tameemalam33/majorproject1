from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .home_catalogue_models import HomeCareService
from .home_catalogue_services import coverage_for_address, estimate_for, normalized_locality, normalized_postal_code
from .homecare_models import HomeCareVisit
from .homecare_services import (
    ASSIGNABLE, COORDINATORS, State, display_name, homecare_candidates, lock_visit_for_update,
    push_update, transition, visit_data, visit_details, visit_scope,
)
from .models import MedicationOrder, User
from .organization_operations_serializers import AwareDateTimeField
from .organization_operations_services import lock_approved_organization
from .scheduling import SchedulingError, lock_schedule_accounts
from .serializers import PositiveIdentifierField
from .views import get_active_local_user, invalid_clinical_payload


class VisitRequest(serializers.Serializer):
    service_id = PositiveIdentifierField()
    patient_name = serializers.CharField(max_length=150)
    patient_age = serializers.IntegerField(min_value=0, max_value=120)
    patient_gender = serializers.CharField(max_length=30)
    contact_phone = serializers.RegexField(r"^\+?[0-9 ()-]{7,23}$")
    address = serializers.CharField(max_length=350)
    locality = serializers.CharField(max_length=100)
    postal_code = serializers.CharField(max_length=20)
    reason = serializers.CharField(max_length=4000)
    preferred_start = AwareDateTimeField()
    recurring_requested = serializers.BooleanField(default=False)
    emergency_confirmed = serializers.BooleanField()

    def validate_emergency_confirmed(self, value):
        if not value:
            raise serializers.ValidationError("If this is urgent or potentially life-threatening, contact local emergency services.")
        return value

    def validate_contact_phone(self, value):
        if not 7 <= sum(char.isdigit() for char in value) <= 18:
            raise serializers.ValidationError("Enter a valid contact number.")
        return value

    def validate_preferred_start(self, value):
        now = timezone.now()
        if not now < value <= now + timedelta(days=366):
            raise serializers.ValidationError("Choose a future date within one year.")
        return value


class VisitFilter(serializers.Serializer):
    organization_id = PositiveIdentifierField(required=False)
    state = serializers.ChoiceField(choices=HomeCareVisit.State.choices, required=False)
    page = serializers.IntegerField(min_value=1, max_value=1000, default=1)


class TransitionInput(serializers.Serializer):
    fields_for_action = {
        "CLAIM": (), "CLARIFY": ("message",), "RESPOND": ("message",),
        "APPROVE": ("assessment_notes", "clinical_instructions"),
        "REJECT": ("assessment_notes", "clinical_instructions"),
        "PROPOSE": ("professional_id", "starts_at"), "ACCEPT": ("proposal_id",), "DECLINE": ("proposal_id",),
        "CONFIRM": ("proposal_id",), "REJECT_PROPOSAL": ("proposal_id",), "EN_ROUTE": (), "ARRIVE": (),
        "START": ("identity_code",), "COMPLETE": (), "CANCEL": (), "MISS": (), "UNAVAILABLE": (),
        "RETURN_FOR_ASSESSMENT": (),
    }
    action = serializers.ChoiceField(choices=tuple(fields_for_action))
    version = serializers.IntegerField(min_value=1, max_value=2**31 - 2)
    message = serializers.CharField(max_length=4000, required=False)
    assessment_notes = serializers.CharField(max_length=6000, required=False)
    clinical_instructions = serializers.CharField(max_length=4000, required=False)
    medication_order_id = PositiveIdentifierField(required=False, allow_null=True)
    authorization_until = serializers.DateField(required=False, allow_null=True)
    professional_id = PositiveIdentifierField(required=False)
    starts_at = AwareDateTimeField(required=False)
    proposal_id = PositiveIdentifierField(required=False)
    identity_code = serializers.RegexField(r"^[0-9]{6}$", required=False)
    draft_version = serializers.IntegerField(min_value=1, max_value=2**31 - 2, required=False)

    def validate(self, values):
        action = values["action"]
        required = set(self.fields_for_action[action])
        extras = {"APPROVE": {"medication_order_id", "authorization_until"}, "COMPLETE": {"draft_version"}}.get(action, set())
        if required - values.keys() or values.keys() - required - extras - {"action", "version"}:
            raise serializers.ValidationError("Provide the fields required for the selected Home Care action.")
        return values


class CandidateQuery(serializers.Serializer):
    starts_at = AwareDateTimeField()


def request_error(error):
    return Response({"error": str(error)}, status=error.status)


def new_visit(request, actor):
    if actor.role != User.Role.PATIENT:
        return Response({"error": "Only a patient can request Home Care."}, status=403)
    payload = VisitRequest(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    data = dict(payload.validated_data)
    service_id = data.pop("service_id")
    data.pop("emergency_confirmed")
    org_id = HomeCareService.objects.filter(pk=service_id, is_active=True).values_list("organization_id", flat=True).first()
    if org_id is None:
        return Response({"error": "This Home Care service is unavailable."}, status=404)
    with transaction.atomic():
        patient = lock_schedule_accounts(actor.pk).get(actor.pk)
        if not patient or not patient.is_active or patient.role != User.Role.PATIENT:
            return Response({"error": "An active patient account is required."}, status=403)
        organization = lock_approved_organization(org_id)
        service = HomeCareService.objects.filter(pk=service_id, organization=organization, is_active=True).first() if organization else None
        if service is None:
            return Response({"error": "This Home Care service is unavailable."}, status=404)
        coverage = coverage_for_address(org_id, data["locality"], data["postal_code"])
        if coverage is None:
            return Response({"error": "The selected organization does not cover this locality and postal code."}, status=400)
        if data["recurring_requested"] and not service.recurring_eligible:
            return Response({"error": "The selected service does not support recurring care."}, status=400)
        data["locality"] = normalized_locality(data["locality"])
        data["postal_code"] = normalized_postal_code(data["postal_code"])
        visit = HomeCareVisit.objects.create(
            patient=patient, organization=organization, service=service, coverage=coverage, **data,
            requested_estimate=estimate_for(service, coverage),
        )
        push_update(visit, patient, request, coordinators=True, clinical_pool=True)
    return Response({"visit": visit_data(visit, patient, detail=True)}, status=201)


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def visits(request):
    actor, error = get_active_local_user(request)
    if error is not None:
        return error
    if request.method == "POST":
        return new_visit(request, actor)
    filters = VisitFilter(data=request.query_params)
    if not filters.is_valid():
        return invalid_clinical_payload(filters)
    context = filters.validated_data
    query = visit_scope(actor, context.get("organization_id"))
    if context.get("state"):
        query = query.filter(state=context["state"])
    page = context["page"]
    start = (page - 1) * 50
    rows = list(visit_details(query).order_by("-created_at", "-pk")[start:start + 51])
    return Response({"visits": [visit_data(row, actor) for row in rows[:50]], "page": page, "has_more": len(rows) > 50})


@never_cache
@api_view(["GET", "PATCH"])
@permission_classes([AllowAny])
def visit_detail(request, visit_id):
    actor, error = get_active_local_user(request)
    if error is not None:
        return error
    context = VisitFilter(data=request.query_params)
    if not context.is_valid():
        return invalid_clinical_payload(context)
    org_id = context.validated_data.get("organization_id")
    if request.method == "GET":
        visit = visit_details(visit_scope(actor, org_id).filter(pk=visit_id)).first()
        if visit is None:
            return Response({"error": "Home Care visit unavailable."}, status=404)
        return Response({"visit": visit_data(visit, actor, detail=True)})
    payload = TransitionInput(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    values = payload.validated_data
    try:
        with transaction.atomic():
            owner_release = actor.role == User.Role.PATIENT and values["action"] in ("CANCEL", "REJECT_PROPOSAL")
            visit, actor = lock_visit_for_update(
                actor, visit_id, org_id, values.get("professional_id"), requires_approved=not owner_release,
            )
            result, identity_failure = transition(visit, actor, values, request)
            if identity_failure:
                return request_error(identity_failure)
            return Response({
                "visit": visit_data(visit, actor, detail=True),
                **({"clinical_result": result} if result else {}),
            })
    except SchedulingError as failure:
        return request_error(failure)
    except IntegrityError:
        return Response({"error": "The visit or professional availability changed. Refresh and try again."}, status=409)


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def candidates(request, visit_id):
    actor, error = get_active_local_user(request)
    if error is not None:
        return error
    if actor.role not in COORDINATORS:
        return Response({"error": "Only authorized coordinators can review candidates."}, status=403)
    visit = visit_details(visit_scope(actor).filter(pk=visit_id)).first()
    if visit is None:
        return Response({"error": "Home Care visit unavailable."}, status=404)
    if visit.state not in ASSIGNABLE:
        return Response({"error": "Clinical approval is required before assignment."}, status=409)
    filters = CandidateQuery(data=request.query_params)
    if not filters.is_valid():
        return invalid_clinical_payload(filters)
    try:
        matches = homecare_candidates(visit, filters.validated_data["starts_at"])
    except SchedulingError as failure:
        return request_error(failure)
    return Response({"candidates": [{"id": row.user_id, "name": display_name(row.user), "role": row.role} for row in matches]})


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def assessment_orders(request, visit_id):
    actor, error = get_active_local_user(request, User.Role.DOCTOR)
    if error is not None:
        return error
    visit = visit_scope(actor).filter(pk=visit_id, assessor=actor, state=State.UNDER_ASSESSMENT).first()
    if visit is None:
        return Response({"error": "Home Care assessment unavailable."}, status=404)
    choices = MedicationOrder.objects.filter(
        prescription__patient_id=visit.patient_id, prescription__organization_id=visit.organization_id,
        prescription__doctor__user=actor, administration__isnull=True, authorized_home_care_visit__isnull=True,
    ).order_by("-created_at", "-pk")[:50]
    return Response({"orders": [
        {"id": row.pk, "medicine_name": row.medicine_name, "dose": row.dose, "route": row.route, "scheduled_at": row.scheduled_at}
        for row in choices
    ]})
