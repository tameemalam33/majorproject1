"""Facility wall-clock schedules and serialized appointment reservations."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import connection, transaction
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone

from .connected_models import ConsultationDraft
from .clinical_services import log_audit_event
from .models import Appointment, AuditLog, DoctorAvailability, DoctorAvailabilityException, OrganizationMembership, User
from .notifications import notify, notify_organization_operations
from .queue_models import EncounterQueue
from .queue_services import encounter_queue_state
from .roster_models import StaffLeave, StaffShift


ACTIVE_APPOINTMENTS = (Appointment.Status.PENDING, Appointment.Status.CONFIRMED)


class SchedulingError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def lock_schedule_accounts(*account_ids):
    """Use a stable lock order across both sides of any appointment reservation."""
    query = User.objects.filter(pk__in=account_ids).order_by("pk")
    return {user.pk: user for user in query.select_for_update(no_key=connection.vendor == "postgresql")}


def parse_scheduling_date(value):
    parsed = date.fromisoformat(str(value))
    if parsed.isoformat() != value or parsed.year < 1900 or parsed.year > 9998:
        raise ValueError("Use YYYY-MM-DD.")
    return parsed


def parse_scheduling_time(value):
    parsed = time.fromisoformat(str(value))
    if parsed.strftime("%H:%M") != value:
        raise ValueError("Use HH:MM.")
    return parsed


def local_instant(day, hour, zone):
    wall = datetime.combine(day, hour)
    first = wall.replace(tzinfo=zone, fold=0)
    second = wall.replace(tzinfo=zone, fold=1)
    # The booking API selects a wall time without an offset. Publish no slot whose
    # wall time is repeated or skipped at a daylight saving transition.
    if first.utcoffset() != second.utcoffset():
        return None
    return first.astimezone(UTC)


def organization_zone(organization):
    try:
        return ZoneInfo(organization.scheduling_timezone)
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise SchedulingError("This organization's scheduling time zone is unavailable.", 409) from error


def appointment_interval(appointment):
    if appointment.scheduled_start is not None and appointment.scheduled_end is not None:
        return appointment.scheduled_start, appointment.scheduled_end
    try:
        zone = ZoneInfo(appointment.schedule_timezone)
    except (ValueError, ZoneInfoNotFoundError):
        return None, None
    return (
        local_instant(appointment.appointment_date, appointment.start_time, zone),
        local_instant(appointment.appointment_date, appointment.end_time, zone),
    )


def appointment_time_data(appointment):
    start, end = appointment_interval(appointment)
    return {
        "timezone": appointment.schedule_timezone,
        "scheduled_start": start.isoformat() if start else None,
        "scheduled_end": end.isoformat() if end else None,
    }


def require_mutable_appointment(appointment, *, future_only=False):
    if appointment.home_care_managed:
        raise SchedulingError("Manage this visit from Home Care.", 409)
    if encounter_queue_state(appointment) == EncounterQueue.State.IN_CONSULTATION or (
        ConsultationDraft.objects.filter(appointment=appointment).exists()
    ):
        raise SchedulingError("This appointment has a consultation in progress.", 409)
    if future_only:
        start, _ = appointment_interval(appointment)
        if start is None or start <= timezone.now():
            raise SchedulingError("This appointment can no longer be changed online.", 409)


def cancel_locked_appointment(appointment, actor, recipients, *, request=None, future_only=False):
    """Cancel a reservation while the participant accounts and appointment are locked."""
    if appointment.status not in ACTIVE_APPOINTMENTS:
        raise SchedulingError("Only pending or confirmed appointments can be cancelled.", 409)
    require_mutable_appointment(appointment, future_only=future_only)
    previous_status = appointment.status
    appointment.status = Appointment.Status.CANCELLED
    appointment.save(update_fields=["status", "updated_at"])
    for recipient_id in set(recipients):
        notify(recipient_id, "APPOINTMENT_CANCELLED", appointment.pk, appointment.updated_at.isoformat())
    notify_organization_operations(
        appointment, f"appointment-cancelled:{appointment.updated_at.isoformat()}", exclude_user_id=actor.pk,
    )
    log_audit_event(
        AuditLog.Action.APPOINTMENT_CANCEL, actor=actor, organization=appointment.organization,
        target_model="Appointment", target_id=appointment.pk, request=request,
        details={"appointment_id": appointment.pk, "previous_status": previous_status},
    )


@transaction.atomic
def cancel_appointment_as_platform_admin(appointment_id, actor, *, request=None):
    appointments = Appointment.objects.filter(pk=appointment_id)
    participant_ids = appointments.values_list("doctor__user_id", "patient_id").first()
    if participant_ids is None:
        raise SchedulingError("Appointment not found.", 404)
    accounts = lock_schedule_accounts(actor.pk, *participant_ids)
    admin = accounts.get(actor.pk)
    if admin is None or not admin.is_active or not admin.is_staff or not admin.is_superuser:
        raise SchedulingError("Administrative cancellation is unavailable.", 403)
    appointment = appointments.select_related("organization", "doctor").select_for_update(of=("self",)).first()
    if appointment is None or (appointment.doctor.user_id, appointment.patient_id) != participant_ids:
        raise SchedulingError("Appointment not found.", 404)
    cancel_locked_appointment(appointment, admin, participant_ids, request=request, future_only=True)


def doctor_appointment_data(appointment):
    return {
        "id": appointment.pk,
        "patient": {
            "id": appointment.patient_id, "name": appointment.patient_name, "age": appointment.patient_age,
            "gender": appointment.patient_gender, "phone": appointment.patient_phone,
        },
        "organization": {
            "id": appointment.organization_id, "name": appointment.organization.name,
            "type": appointment.organization.organization_type,
        },
        "appointment_date": appointment.appointment_date.isoformat(),
        "start_time": appointment.start_time.strftime("%H:%M"), "end_time": appointment.end_time.strftime("%H:%M"),
        "visit_type": appointment.visit_type, "existing_conditions": appointment.existing_conditions,
        "reason_for_visit": appointment.reason_for_visit,
        "home_address": appointment.home_address if appointment.visit_type == Appointment.VisitType.HOME else "",
        "status": appointment.status, "created_at": appointment.created_at.isoformat(),
        **appointment_time_data(appointment),
    }


def upcoming_filter(now=None):
    now = now or timezone.now()
    utc_date = now.astimezone(UTC).date()
    utc_time = now.astimezone(UTC).time().replace(tzinfo=None)
    # Existing rows predate facility zones and were booked against UTC wall time.
    return Q(status__in=ACTIVE_APPOINTMENTS) & (
        Q(scheduled_start__gt=now)
        | Q(scheduled_start__isnull=True, appointment_date__gt=utc_date)
        | Q(scheduled_start__isnull=True, appointment_date=utc_date, start_time__gt=utc_time)
    )


def upcoming_appointments(query, now=None):
    return query.filter(upcoming_filter(now))


def intersects(start, end, other_start, other_end):
    return start < other_end and other_start < end


def overlapping_appointments(appointments, start, end):
    """Select possible overlaps, including preexisting appointments without UTC columns."""
    # IANA offsets are under 24 hours. Widen only the legacy wall-date search.
    legacy_dates = (start.date() - timedelta(days=1), end.date() + timedelta(days=1))
    return appointments.filter(status__in=ACTIVE_APPOINTMENTS, home_care_managed=False).filter(
        Q(scheduled_start__lt=end, scheduled_end__gt=start)
        | Q(scheduled_start__isnull=True, appointment_date__range=legacy_dates)
    )


def appointment_conflicts(doctor, patient, start, end, *, exclude_id=None):
    """Evaluate a bounded date window for older rows and UTC intervals for new reservations."""
    participants = Q(doctor=doctor)
    if patient is not None:
        participants |= Q(patient=patient)
    queryset = overlapping_appointments(Appointment.objects.filter(participants), start, end)
    if exclude_id is not None:
        queryset = queryset.exclude(pk=exclude_id)
    fields = ("appointment_date", "start_time", "end_time", "schedule_timezone", "scheduled_start", "scheduled_end", "doctor_id")
    intervals = []
    for appointment in queryset.only(*fields):
        other_start, other_end = appointment_interval(appointment)
        if other_start is not None and other_end is not None and intersects(start, end, other_start, other_end):
            intervals.append((other_start, other_end, appointment.doctor_id == doctor.pk))
    from .homecare_scheduling import active_homecare_reservations

    home = active_homecare_reservations()
    staff_intervals = home.filter(
        professional_id=doctor.user_id, blocked_from__lt=end, blocked_until__gt=start,
    ).values_list("blocked_from", "blocked_until")
    intervals.extend((first, last, True) for first, last in staff_intervals)
    if patient is not None:
        patient_intervals = home.filter(
            visit__patient_id=patient.pk, starts_at__lt=end, ends_at__gt=start,
        ).values_list("starts_at", "ends_at")
        intervals.extend((first, last, False) for first, last in patient_intervals)
    return intervals


def active_roster_assignments(queryset):
    """Apply current facility membership without disclosing the scope of other reservations."""
    memberships = OrganizationMembership.objects.filter(
        user_id=OuterRef("staff_id"), organization_id=OuterRef("organization_id"),
        is_active=True, user__is_active=True, role=F("user__role"),
        organization__verification_status="APPROVED",
    )
    return queryset.filter(Exists(memberships))


def staff_commitments(staff_ids, start, end, *, organization_id):
    """Return (staff id, starts, ends) UTC ranges that block a facility appointment."""
    interval = {"staff_id__in": staff_ids, "starts_at__lt": end, "ends_at__gt": start}
    shifts = active_roster_assignments(StaffShift.objects.filter(cancelled_at__isnull=True, **interval)).filter(
        Q(kind=StaffShift.Kind.OFF_DUTY) | ~Q(organization_id=organization_id),
    )
    leave = active_roster_assignments(StaffLeave.objects.filter(status=StaffLeave.Status.APPROVED, **interval))
    fields = ("staff_id", "starts_at", "ends_at")
    return [*shifts.order_by().values_list(*fields), *leave.order_by().values_list(*fields)]

@dataclass(frozen=True)
class Slot:
    start: time
    end: time
    scheduled_start: datetime
    scheduled_end: datetime
    state: str

    def as_dict(self):
        return {
            "start_time": self.start.strftime("%H:%M"), "end_time": self.end.strftime("%H:%M"),
            "status": self.state, "is_available": self.state == "AVAILABLE",
            "scheduled_start": self.scheduled_start.isoformat(), "scheduled_end": self.scheduled_end.isoformat(),
        }


class PublicAvailabilityContext:
    def __init__(self, memberships, availability, exceptions, appointments, home_care, shifts, leave):
        self.memberships = memberships
        self.availability = availability
        self.exceptions = exceptions
        self.appointments = appointments
        self.home_care = home_care
        self.shifts = shifts
        self.leave = leave

    def conflicts(self, doctor, organization, start, end):
        intervals = [
            (first, last, True) for first, last in self.appointments.get(doctor.pk, [])
            if intersects(start, end, first, last)
        ]
        intervals.extend(
            (first, last, True) for first, last in self.home_care.get(doctor.user_id, [])
            if intersects(start, end, first, last)
        )
        return intervals

    def commitments(self, doctor, organization, start, end):
        intervals = [
            (first, last) for shift_org, kind, first, last in self.shifts.get(doctor.user_id, [])
            if (kind == StaffShift.Kind.OFF_DUTY or shift_org != organization.pk) and intersects(start, end, first, last)
        ]
        intervals.extend(
            (first, last) for first, last in self.leave.get(doctor.user_id, []) if intersects(start, end, first, last)
        )
        return intervals


def _blocks(day, start, end, breaks):
    """Split working hours at breaks so the slot cadence starts again afterward."""
    cursor = start
    for break_start, break_end in sorted(breaks):
        if not intersects(start, end, break_start, break_end):
            continue
        if cursor < break_start:
            yield datetime.combine(day, cursor), datetime.combine(day, break_start)
        cursor = max(cursor, break_end)
    if cursor < end:
        yield datetime.combine(day, cursor), datetime.combine(day, end)


def schedule_windows(day, zone, hours, blocked_hours):
    slots = []
    for window in hours:
        duration = timedelta(minutes=window.slot_duration_minutes)
        if duration <= timedelta(0):
            continue
        breaks = blocked_hours + [
            (parse_scheduling_time(item["start_time"]), parse_scheduling_time(item["end_time"]))
            for item in getattr(window, "breaks", [])
        ]
        for start, end in _blocks(day, window.start_time, window.end_time, breaks):
            while start + duration <= end:
                finish = start + duration
                first, last = local_instant(day, start.time(), zone), local_instant(day, finish.time(), zone)
                if first is not None and last is not None and last - first == duration:
                    slots.append((start.time(), finish.time(), first, last))
                start = finish
    return slots


def available_slots(doctor, organization, day, *, patient=None, exclude_id=None, now=None, context=None):
    zone = organization_zone(organization)
    now = now or timezone.now()
    if day < now.astimezone(zone).date():
        raise SchedulingError("Past dates are not allowed.")
    exceptions = (
        [item for item in context.exceptions.get((doctor.pk, organization.pk), [])
         if item.date <= day <= item.end_date]
        if context is not None else list(DoctorAvailabilityException.objects.filter(
            doctor=doctor, organization=organization, date__lte=day, end_date__gte=day,
        ))
    )
    blocked = [item for item in exceptions if item.kind == DoctorAvailabilityException.Kind.UNAVAILABLE]
    if any(item.start_time is None for item in blocked):
        return []
    blocked_hours = [(item.start_time, item.end_time) for item in blocked]
    special = [item for item in exceptions if item.kind == DoctorAvailabilityException.Kind.AVAILABLE]
    hours = special or (
        context.availability.get((doctor.pk, organization.pk, day.weekday()), [])
        if context is not None else DoctorAvailability.objects.filter(
            doctor=doctor, organization=organization, weekday=day.weekday(), is_active=True,
        ).order_by("start_time")
    )
    slots = schedule_windows(day, zone, hours, blocked_hours)
    if not slots:
        return []
    start_limit, end_limit = min(row[2] for row in slots), max(row[3] for row in slots)
    if context is None:
        conflicts = appointment_conflicts(doctor, patient, start_limit, end_limit, exclude_id=exclude_id)
        commitments = staff_commitments([doctor.user_id], start_limit, end_limit, organization_id=organization.pk)
    else:
        conflicts = context.conflicts(doctor, organization, start_limit, end_limit)
        commitments = context.commitments(doctor, organization, start_limit, end_limit)
    result = []
    for start, end, first, last in sorted(slots):
        overlapping = [doctor_conflict for other_start, other_end, doctor_conflict in conflicts
                       if intersects(first, last, other_start, other_end)]
        state = "AVAILABLE"
        if first <= now:
            state = "PAST"
        elif any(overlapping):
            state = "BOOKED"
        elif overlapping:
            state = "PATIENT_CONFLICT"
        elif any(intersects(first, last, shift_start, shift_end) for _, shift_start, shift_end in commitments):
            state = "UNAVAILABLE"
        result.append(Slot(start, end, first, last, state))
    return result


def build_public_availability_context(profiles, *, now=None):
    """Batch scheduler inputs for a bounded public discovery scan."""
    from .homecare_scheduling import active_homecare_reservations

    now = now or timezone.now()
    profiles = list(profiles)
    memberships = {profile.pk: list(getattr(profile.user, "public_availability_memberships", [])) for profile in profiles}
    doctor_ids = [profile.pk for profile in profiles]
    user_ids = [profile.user_id for profile in profiles]
    organization_ids = sorted({membership.organization_id for rows in memberships.values() for membership in rows})
    if not doctor_ids or not organization_ids:
        return PublicAvailabilityContext(memberships, {}, {}, {}, {}, {}, {})
    availability = {}
    for item in DoctorAvailability.objects.filter(
        doctor_id__in=doctor_ids, organization_id__in=organization_ids, is_active=True,
    ).order_by("start_time"):
        availability.setdefault((item.doctor_id, item.organization_id, item.weekday), []).append(item)
    date_start = now.astimezone(UTC).date() - timedelta(days=1)
    date_end = date_start + timedelta(days=17)
    exceptions = {}
    for item in DoctorAvailabilityException.objects.filter(
        doctor_id__in=doctor_ids, organization_id__in=organization_ids,
        date__lte=date_end, end_date__gte=date_start,
    ):
        exceptions.setdefault((item.doctor_id, item.organization_id), []).append(item)
    range_end = now + timedelta(days=17)
    appointments = {}
    appointment_rows = overlapping_appointments(
        Appointment.objects.filter(doctor_id__in=doctor_ids), now, range_end,
    ).only("appointment_date", "start_time", "end_time", "schedule_timezone", "scheduled_start", "scheduled_end", "doctor_id")
    for appointment in appointment_rows:
        first, last = appointment_interval(appointment)
        if first is not None and last is not None:
            appointments.setdefault(appointment.doctor_id, []).append((first, last))
    home_care = {}
    for first, last, user_id in active_homecare_reservations(now).filter(
        professional_id__in=user_ids, blocked_from__lt=range_end, blocked_until__gt=now,
    ).values_list("blocked_from", "blocked_until", "professional_id"):
        home_care.setdefault(user_id, []).append((first, last))
    shifts = {}
    shift_rows = active_roster_assignments(StaffShift.objects.filter(
        staff_id__in=user_ids, cancelled_at__isnull=True, starts_at__lt=range_end, ends_at__gt=now,
    ))
    for user_id, organization_id, kind, first, last in shift_rows.values_list(
        "staff_id", "organization_id", "kind", "starts_at", "ends_at",
    ):
        shifts.setdefault(user_id, []).append((organization_id, kind, first, last))
    leave = {}
    leave_rows = active_roster_assignments(StaffLeave.objects.filter(
        staff_id__in=user_ids, status=StaffLeave.Status.APPROVED, starts_at__lt=range_end, ends_at__gt=now,
    ))
    for user_id, first, last in leave_rows.values_list("staff_id", "starts_at", "ends_at"):
        leave.setdefault(user_id, []).append((first, last))
    return PublicAvailabilityContext(memberships, availability, exceptions, appointments, home_care, shifts, leave)


def next_public_slot(doctor, *, days=7, start_day=None, memberships_queryset=None, now=None, context=None):
    """Use the booking slot generator for a bounded public availability search."""
    now = now or timezone.now()
    memberships = (context.memberships.get(doctor.pk, []) if context is not None else memberships_queryset) if (context is not None or memberships_queryset is not None) else OrganizationMembership.objects.filter(
        user_id=doctor.user_id, role=User.Role.DOCTOR, is_active=True,
        organization__verification_status="APPROVED",
    ).select_related("organization")
    for membership in memberships:
        organization = membership.organization
        first_day = start_day or now.astimezone(organization_zone(organization)).date()
        for offset in range(days):
            day = first_day + timedelta(days=offset)
            try:
                slot = next((item for item in available_slots(doctor, organization, day, now=now, context=context)
                             if item.state == "AVAILABLE"), None)
            except SchedulingError:
                slot = None
            if slot is not None:
                return {
                    "scheduled_start": slot.scheduled_start.isoformat(),
                    "scheduled_end": slot.scheduled_end.isoformat(),
                    "timezone": organization.scheduling_timezone,
                    "organization_id": organization.pk,
                    "organization_name": organization.name,
                }
    return None


def require_available_slot(doctor, organization, day, start_time, patient, *, exclude_id=None):
    zone = organization_zone(organization)
    now = timezone.now()
    first = local_instant(day, start_time, zone)
    if first is None:
        raise SchedulingError("This local time is unavailable because of a clock change.")
    if first <= now:
        raise SchedulingError("This appointment time has already passed.")
    slot = next((slot for slot in available_slots(
        doctor, organization, day, patient=patient, exclude_id=exclude_id, now=now,
    ) if slot.start == start_time), None)
    if slot is None:
        raise SchedulingError("The selected time is outside the doctor's available schedule.")
    if slot.state == "BOOKED":
        raise SchedulingError("This time slot is already booked. Please choose another time.", 409)
    if slot.state == "PATIENT_CONFLICT":
        raise SchedulingError("You already have an appointment during this time.", 409)
    if slot.state == "UNAVAILABLE":
        raise SchedulingError("This appointment time is no longer available. Please choose another time.", 409)
    return slot
