from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db.models import F, Q
from django.utils import timezone

from .home_catalogue_services import coverage_for_address, eligible_home_care_memberships, service_is_open
from .homecare_models import HomeCareAssignment, HomeCareVisit
from .models import Appointment
from .roster_models import StaffShift
from .scheduling import (
    SchedulingError, active_roster_assignments, appointment_interval, intersects, organization_zone,
    overlapping_appointments, staff_commitments,
)


State = HomeCareVisit.State
AssignmentStatus = HomeCareAssignment.Status
PENDING_ASSIGNMENT_STATES = (State.AWAITING_PROFESSIONAL, State.AWAITING_PATIENT)
RESERVED_VISIT_STATES = (State.SCHEDULED, State.EN_ROUTE, State.ARRIVED, State.IN_PROGRESS)


def active_homecare_reservations(now=None):
    """Use the visit's current reservation and ignore lapsed provisional holds."""
    now = now or timezone.now()
    return HomeCareAssignment.objects.filter(visit__current_assignment_id=F("pk")).filter(
        Q(visit__state__in=PENDING_ASSIGNMENT_STATES,
          status__in=(AssignmentStatus.PROPOSED, AssignmentStatus.ACCEPTED), expires_at__gt=now)
        | Q(visit__state__in=RESERVED_VISIT_STATES, status=AssignmentStatus.CONFIRMED)
    )


def homecare_commitment_conflicts(staff_id, start, end, *, compatible_facility=None):
    rows = active_homecare_reservations().filter(professional_id=staff_id, blocked_from__lt=end, blocked_until__gt=start)
    if compatible_facility is not None:
        rows = rows.exclude(visit__organization_id=compatible_facility)
    return rows.exists()


def ensure_homecare_shift_coverage(shift, *, new_start=None, new_end=None, new_kind=None):
    """Reject removing the on-duty coverage underpinning an existing hold or visit."""
    if shift.kind == StaffShift.Kind.OFF_DUTY:
        return
    rows = active_homecare_reservations().filter(
        professional_id=shift.staff_id, visit__organization_id=shift.organization_id,
        blocked_from__gte=shift.starts_at, blocked_until__lte=shift.ends_at,
    )
    if new_start is not None and new_kind != StaffShift.Kind.OFF_DUTY:
        rows = rows.exclude(blocked_from__gte=new_start, blocked_until__lte=new_end)
    if rows.exists():
        raise SchedulingError("This shift covers a Home Care commitment. Replace or cancel the visit before changing the shift.", 409)


@dataclass(frozen=True)
class VisitWindow:
    start: datetime
    end: datetime
    blocked_from: datetime
    blocked_until: datetime
    timezone_name: str
    buffer_minutes: int


def visit_window(visit, starts_at):
    zone = organization_zone(visit.organization)
    if starts_at <= timezone.now():
        raise SchedulingError("Choose a future start time.")
    end = starts_at + timedelta(minutes=visit.service.duration_minutes)
    local_start, local_end = starts_at.astimezone(zone), end.astimezone(zone)
    if local_end.date() != local_start.date() or local_end.time() <= local_start.time():
        raise SchedulingError("The visit must end later on its service date.", 409)
    if visit.authorization_until and end.astimezone(zone).date() > visit.authorization_until:
        raise SchedulingError("That slot falls outside the clinical authorization period.", 409)
    if not service_is_open(visit.service, starts_at, end):
        raise SchedulingError("The visit falls outside the service operating hours.", 409)
    buffer = visit.coverage.travel_buffer_minutes
    padding = timedelta(minutes=buffer)
    return VisitWindow(starts_at, end, starts_at - padding, end + padding, zone.key, buffer)


def homecare_candidates(visit, starts_at, *, professional_id=None):
    coverage = coverage_for_address(visit.organization_id, visit.locality, visit.postal_code)
    if not visit.service.is_active or not coverage or coverage.pk != visit.coverage_id:
        raise SchedulingError("Home Care is unavailable for this service or coverage area.", 409)
    window = visit_window(visit, starts_at)
    on_duty = active_roster_assignments(StaffShift.objects.filter(
        organization_id=visit.organization_id, cancelled_at__isnull=True,
        starts_at__lte=window.blocked_from, ends_at__gte=window.blocked_until,
    ).exclude(kind=StaffShift.Kind.OFF_DUTY))
    staff = eligible_home_care_memberships(visit.service).filter(user_id__in=on_duty.values("staff_id"))
    if professional_id is not None:
        staff = staff.filter(user_id=professional_id)
    staff = list(staff.select_related("user").order_by("user__first_name", "user__last_name", "user_id")[:100])
    staff_ids = {row.user_id for row in staff}
    if not staff_ids:
        return []
    conflicts = active_homecare_reservations().exclude(visit_id=visit.pk).filter(
        Q(visit__patient_id=visit.patient_id, starts_at__lt=window.end, ends_at__gt=window.start)
        | Q(professional_id__in=staff_ids, blocked_from__lt=window.blocked_until, blocked_until__gt=window.blocked_from)
    )
    blocked = set()
    for existing in conflicts.values("visit__patient_id", "professional_id", "starts_at", "ends_at", "blocked_from", "blocked_until"):
        if existing["visit__patient_id"] == visit.patient_id and intersects(
            window.start, window.end, existing["starts_at"], existing["ends_at"],
        ):
            return []
        if intersects(window.blocked_from, window.blocked_until, existing["blocked_from"], existing["blocked_until"]):
            blocked.add(existing["professional_id"])
    appointments = overlapping_appointments(
        Appointment.objects.filter(Q(doctor__user_id__in=staff_ids) | Q(patient_id=visit.patient_id)),
        window.blocked_from, window.blocked_until,
    ).select_related("doctor")
    for appointment in appointments:
        first, last = appointment_interval(appointment)
        if first is None or last is None:
            continue
        if appointment.patient_id == visit.patient_id and intersects(window.start, window.end, first, last):
            return []
        if intersects(window.blocked_from, window.blocked_until, first, last):
            blocked.add(appointment.doctor.user_id)
    blocked.update(staff_id for staff_id, _, _ in staff_commitments(
        staff_ids, window.blocked_from, window.blocked_until, organization_id=visit.organization_id,
    ))
    return [row for row in staff if row.user_id not in blocked]
