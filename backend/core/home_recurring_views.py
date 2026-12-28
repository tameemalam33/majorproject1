from django.db import IntegrityError, transaction
from django.db.models import Prefetch
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import views
from .home_recurring_models import HomeCareOccurrence, HomeCarePlan
from .home_recurring_services import authorized_source, build_occurrences, coverage_and_estimate, plan_event
from .homecare_models import HomeCareVisit
from .models import Organization, OrganizationMembership, User
from .scheduling import SchedulingError, lock_schedule_accounts, organization_zone
from .serializers import PositiveIdentifierField


class PlanQuery(serializers.Serializer):
    organization_id = PositiveIdentifierField(required=False)
    before = PositiveIdentifierField(required=False)


class PlanCreate(serializers.Serializer):
    source_visit_id = PositiveIdentifierField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    weekdays = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=7), min_length=1, max_length=7)
    visit_times = serializers.ListField(
        child=serializers.TimeField(input_formats=["%H:%M"]), min_length=1, max_length=8,
    )

    def validate(self, data):
        first, last = data["start_date"], data["end_date"]
        if not (1900 <= first.year <= last.year <= 9998 and 0 <= (last - first).days <= 365):
            raise serializers.ValidationError("Select an authorized treatment period of up to one year.")
        if len(set(data["visit_times"])) != len(data["visit_times"]) or len(set(data["weekdays"])) != len(data["weekdays"]):
            raise serializers.ValidationError("Use each day and preferred time only once.")
        return data


class PlanAction(serializers.Serializer):
    action = serializers.ChoiceField(choices=("CONFIRM", "PAUSE", "RESUME", "CANCEL"))
    version = PositiveIdentifierField()


TRANSITIONS = {
    "CONFIRM": ([HomeCarePlan.Status.PROPOSED], HomeCarePlan.Status.ACTIVE),
    "PAUSE": ([HomeCarePlan.Status.ACTIVE], HomeCarePlan.Status.PAUSED),
    "RESUME": ([HomeCarePlan.Status.PAUSED], HomeCarePlan.Status.ACTIVE),
    "CANCEL": (
        [HomeCarePlan.Status.PROPOSED, HomeCarePlan.Status.ACTIVE, HomeCarePlan.Status.PAUSED], HomeCarePlan.Status.CANCELLED,
    ),
}


def plan_scope(actor):
    plans = HomeCarePlan.objects.all()
    if actor.role == User.Role.PATIENT:
        return plans.filter(source_visit__patient=actor, source_visit__patient__is_active=True)
    eligible = OrganizationMembership.objects.filter(
        user=actor, role=actor.role, is_active=True, user__role=actor.role, user__is_active=True,
        organization__verification_status=Organization.VerificationStatus.APPROVED,
    )
    if actor.role == User.Role.DOCTOR:
        eligible = eligible.filter(user__doctor_profile__is_verified=True)
        plans = plans.filter(authorized_by=actor)
    elif actor.role not in (User.Role.ORGANIZATION_ADMIN, User.Role.RECEPTIONIST):
        return plans.none()
    return plans.filter(source_visit__organization_id__in=eligible.values("organization_id"))


def occurrence_data(item):
    return {
        "id": item.pk, "preferred_start": item.preferred_start, "status": item.status,
        "visit_id": item.visit_id, "visit_state": item.visit.state if item.visit_id else None,
        "block_reason": item.block_reason,
    }


def plan_data(plan, *, detail=False):
    source = plan.source_visit
    rows = getattr(plan, "preview", None)
    if rows is None:
        query = plan.occurrences.select_related("visit")
        rows = list(query if detail else query[:15])
    return {
        "id": plan.pk, "source_visit_id": source.pk, "organization_id": source.organization_id,
        "organization_name": source.organization.name, "service_name": source.service.name,
        "start_date": plan.start_date, "end_date": plan.end_date, "timezone": plan.timezone,
        "weekdays": plan.weekdays, "visit_times": plan.visit_times, "estimate": plan.estimate,
        "status": plan.status, "version": plan.version, "occurrences": [occurrence_data(item) for item in rows],
    }


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def home_care_plans(request):
    actor, error = views.get_active_local_user(request)
    if error is not None:
        return error
    scope = PlanQuery(data=request.query_params)
    if not scope.is_valid():
        return views.invalid_clinical_payload(scope)
    organization_id = scope.validated_data.get("organization_id")
    if actor.role not in (User.Role.PATIENT, User.Role.DOCTOR, User.Role.ORGANIZATION_ADMIN, User.Role.RECEPTIONIST):
        return Response({"error": "Recurring care is unavailable in this workspace."}, status=403)
    if request.method == "GET":
        plans = plan_scope(actor).select_related("source_visit__organization", "source_visit__service")
        if organization_id:
            plans = plans.filter(source_visit__organization_id=organization_id)
        if before := scope.validated_data.get("before"):
            plans = plans.filter(pk__lt=before)
        preview = HomeCareOccurrence.objects.select_related("visit").order_by("-preferred_start", "-pk")[:15]
        rows = list(plans.prefetch_related(Prefetch("occurrences", queryset=preview, to_attr="preview"))[:31])
        return Response({"plans": [plan_data(plan) for plan in rows[:30]], "has_more": len(rows) > 30})

    if actor.role != User.Role.DOCTOR:
        return Response({"error": "An assessing doctor must propose recurring care."}, status=403)
    payload = PlanCreate(data=request.data)
    if not payload.is_valid():
        return views.invalid_clinical_payload(payload)
    data = payload.validated_data
    visit_id = data["source_visit_id"]
    sources = HomeCareVisit.objects.filter(pk=visit_id, assessor=actor)
    if organization_id is not None:
        sources = sources.filter(organization_id=organization_id)
    patient_id = sources.values_list("patient_id", flat=True).first()
    if patient_id is None:
        return Response({"error": "Visit not found."}, status=404)
    try:
        with transaction.atomic():
            accounts = lock_schedule_accounts(actor.pk, patient_id)
            source = sources.select_for_update(of=("self",)).select_related("organization", "service", "patient").first()
            if not source or actor.pk not in accounts or not authorized_source(source, accounts[actor.pk], data["end_date"]):
                return Response({"error": "An eligible, current clinical assessment is required for this treatment period."}, status=403)
            coverage, estimate = coverage_and_estimate(source)
            if coverage is None:
                return Response({"error": "This service is unavailable for recurring care at this address."}, status=409)
            zone = organization_zone(source.organization)
            rows = build_occurrences(data, source.service, zone, timezone.now())
            plan = HomeCarePlan.objects.create(
                source_visit=source, authorized_by=actor, start_date=data["start_date"], end_date=data["end_date"],
                timezone=str(zone), weekdays=sorted(data["weekdays"]),
                visit_times=sorted(clock.strftime("%H:%M") for clock in data["visit_times"]), estimate=estimate,
            )
            for row in rows:
                row.plan = plan
            HomeCareOccurrence.objects.bulk_create(rows, batch_size=250)
            plan_event(request, actor, plan)
    except SchedulingError as error:
        return Response({"error": str(error)}, status=error.status)
    except IntegrityError:
        return Response({"error": "This visit already has an open recurring care plan."}, status=409)
    return Response({"plan": plan_data(plan)}, status=201)


@never_cache
@api_view(["GET", "PATCH"])
@permission_classes([AllowAny])
def home_care_plan_detail(request, plan_id):
    actor, error = views.get_active_local_user(request)
    if error is not None:
        return error
    plans = plan_scope(actor).filter(pk=plan_id).select_related(
        "source_visit__organization", "source_visit__service", "source_visit__patient",
    )
    if request.method == "GET":
        found = plans.first()
        if found is None:
            return Response({"error": "Recurring care plan not found."}, status=404)
        return Response({"plan": plan_data(found, detail=True)})
    if actor.role not in (User.Role.DOCTOR, User.Role.PATIENT):
        return Response({"error": "This role cannot change recurring care consent."}, status=403)
    payload = PlanAction(data=request.data)
    if not payload.is_valid():
        return views.invalid_clinical_payload(payload)
    data = payload.validated_data
    if data["action"] in ("CONFIRM", "RESUME") and actor.role != User.Role.PATIENT:
        return Response({"error": "Patient consent is required."}, status=403)
    identities = plans.values_list("authorized_by_id", "source_visit__patient_id").first()
    if identities is None:
        return Response({"error": "Recurring care plan not found."}, status=404)
    author_id, patient_id = identities
    with transaction.atomic():
        accounts = lock_schedule_accounts(actor.pk, author_id, patient_id)
        plan = plans.select_for_update(of=("self",)).first()
        if plan is None:
            return Response({"error": "Recurring care plan not found."}, status=404)
        allowed, next_status = TRANSITIONS[data["action"]]
        if plan.version != data["version"] or plan.status not in allowed:
            return Response({"error": "The recurring care plan changed. Refresh before trying again."}, status=409)
        if next_status == HomeCarePlan.Status.ACTIVE:
            source = plan.source_visit
            _, estimate = coverage_and_estimate(source)
            if author_id not in accounts or not authorized_source(source, accounts[author_id], plan.end_date):
                return Response({"error": "The clinical authorization requires a new review."}, status=409)
            if estimate != plan.estimate:
                return Response({"error": "The service or estimated charges changed. Ask for a new recurring care proposal."}, status=409)
            if not plan.occurrences.filter(status=HomeCareOccurrence.Status.PENDING,
                                           preferred_start__gt=timezone.now()).exists():
                return Response({"error": "No future preferred visits remain in this plan."}, status=409)
            plan.consented_at = timezone.now()
        if next_status == HomeCarePlan.Status.CANCELLED:
            plan.occurrences.filter(status=HomeCareOccurrence.Status.PENDING).update(status=HomeCareOccurrence.Status.CANCELLED)
        plan.status = next_status
        plan.version += 1
        plan.save(update_fields=["status", "version", "consented_at", "updated_at"])
        plan_event(request, actor, plan)
    return Response({"plan": plan_data(plan, detail=True)})
