from datetime import UTC, datetime, time, timedelta

from django.db.models import Count, OuterRef, Subquery
from django.db.models.functions import TruncDate
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import views
from .home_recurring_models import HomeCarePlan
from .homecare_models import HomeCareAssignment, HomeCareVisit
from .models import Organization
from .organization_operations_serializers import AnalyticsRange
from .scheduling import SchedulingError, organization_zone


State = HomeCareVisit.State


def analytics_period(request, zone):
    limits = AnalyticsRange(data={target: request.query_params[source] for source, target in (
        ("from", "start"), ("to", "end"),
    ) if source in request.query_params})
    if not limits.is_valid():
        return None, views.invalid_clinical_payload(limits)
    today = timezone.localdate(timezone=zone)
    last = limits.validated_data.get("end", today)
    if not 1900 <= last.year <= 9998:
        return None, Response({"error": "Choose dates between 1900 and 9998."}, status=400)
    first = limits.validated_data.get("start", last - timedelta(days=29))
    if not 1900 <= first.year <= 9998 or last < first or (last - first).days >= 92:
        return None, Response({"error": "Choose a date range of one to 92 days."}, status=400)
    return (first, last), None


def operational_counts(visits, plans, bounds, zone):
    first, last = bounds
    start_at = datetime.combine(first, time.min, tzinfo=zone)
    end_at = datetime.combine(last + timedelta(days=1), time.min, tzinfo=zone)
    requests = visits.filter(created_at__gte=start_at, created_at__lt=end_at)
    status = dict(requests.values_list("state").annotate(total=Count("pk")))
    daily = dict(requests.annotate(day=TruncDate("created_at", tzinfo=zone)).values_list("day").annotate(total=Count("pk")))
    demand = requests.values("service_id", "service__name").annotate(total=Count("pk")).order_by("-total", "service_id")
    last_booking = HomeCareAssignment.objects.filter(
        visit=OuterRef("pk"), confirmed_at__isnull=False,
    ).order_by("-confirmed_at", "-pk").values("starts_at")[:1]
    planned = visits.annotate(last_booked_start=Subquery(last_booking)).filter(
        last_booked_start__gte=start_at, last_booked_start__lt=end_at,
    )
    schedules = dict(planned.values_list("state").annotate(total=Count("pk")))
    upcoming = sum(schedules.get(state, 0) for state in (State.SCHEDULED, State.EN_ROUTE, State.ARRIVED, State.IN_PROGRESS))
    completed = schedules.get(State.COMPLETED, 0)
    cancelled, missed = schedules.get(State.CANCELLED, 0), schedules.get(State.MISSED, 0)
    outcomes = completed + cancelled + missed
    active_plans = plans.filter(start_date__lte=last, end_date__gte=first)
    counts = dict(active_plans.values_list("status").order_by().annotate(total=Count("pk")))
    return {
        "from": first, "to": last, "timezone": str(zone),
        "request_count": sum(status.values()),
        "requests_by_state": {value: status.get(value, 0) for value in State.values},
        "daily_requests": [
            {"date": day, "count": daily.get(day, 0)}
            for day in (first + timedelta(days=offset) for offset in range((last - first).days + 1))
        ],
        "service_demand": [{"id": row["service_id"], "name": row["service__name"], "count": row["total"]} for row in demand[:100]],
        "scheduled_visits": upcoming, "completed_visits": completed, "cancelled_visits": cancelled, "missed_visits": missed,
        "cancellation_rate": round(100 * cancelled / outcomes, 1) if outcomes else None,
        "missed_rate": round(100 * missed / outcomes, 1) if outcomes else None,
        "recurring_plans": {value: counts.get(value, 0) for value in HomeCarePlan.Status.values},
        "recurring_requests": requests.filter(recurring_occurrence__isnull=False).count(),
    }, start_at, end_at


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def organization_home_care_analytics(request, organization_id):
    _, membership, error = views.get_authenticated_organization_admin(request, organization_id)
    if error is not None:
        return error
    try:
        zone = organization_zone(membership.organization)
    except SchedulingError as failure:
        return Response({"error": str(failure)}, status=failure.status)
    bounds, error = analytics_period(request, zone)
    if error is not None:
        return error
    visits = HomeCareVisit.objects.filter(organization_id=organization_id)
    plans = HomeCarePlan.objects.filter(source_visit__organization_id=organization_id)
    data, start_at, end_at = operational_counts(visits, plans, bounds, zone)
    staff = visits.filter(
        current_assignment__starts_at__gte=start_at, current_assignment__starts_at__lt=end_at,
        current_assignment__status=HomeCareAssignment.Status.CONFIRMED,
        state__in=(State.SCHEDULED, State.EN_ROUTE, State.ARRIVED, State.IN_PROGRESS, State.COMPLETED, State.MISSED),
    ).values(
        "current_assignment__professional_id", "current_assignment__professional__first_name",
        "current_assignment__professional__last_name", "current_assignment__professional__username",
        "current_assignment__professional__role", "state",
    ).annotate(count=Count("pk")).order_by("current_assignment__professional_id")
    grouped = {}
    for row in staff:
        professional_id = row["current_assignment__professional_id"]
        full_name = f"{row['current_assignment__professional__first_name']} {row['current_assignment__professional__last_name']}".strip()
        summary = grouped.setdefault(professional_id, {
            "id": professional_id, "name": full_name or row["current_assignment__professional__username"],
            "role": row["current_assignment__professional__role"], "scheduled": 0, "completed": 0, "missed": 0,
        })
        key = {State.COMPLETED: "completed", State.MISSED: "missed"}.get(row["state"], "scheduled")
        summary[key] += row["count"]
    data["staff_workload"] = sorted(grouped.values(), key=lambda item: (-item["completed"], item["name"], item["id"]))
    return Response(data)


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def platform_home_care_analytics(request):
    from .platform_access import require_platform
    from .platform_models import PlatformPermission

    _, error = require_platform(request, PlatformPermission.ANALYTICS)
    if error is not None:
        return error
    bounds, error = analytics_period(request, UTC)
    if error is not None:
        return error
    data, _, _ = operational_counts(HomeCareVisit.objects.all(), HomeCarePlan.objects.all(), bounds, UTC)
    counts = dict(Organization.objects.filter(home_care_services__is_active=True).values_list(
        "verification_status",
    ).annotate(total=Count("pk", distinct=True)))
    data["organizations_by_status"] = {status: counts.get(status, 0) for status in Organization.VerificationStatus.values}
    return Response(data)
