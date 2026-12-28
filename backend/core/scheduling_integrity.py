from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from heapq import heappop, heappush

from django.db import connections
from django.utils import timezone

from .homecare_scheduling import active_homecare_reservations
from .models import Appointment
from .roster_models import StaffLeave, StaffShift
from .scheduling import ACTIVE_APPOINTMENTS, active_roster_assignments, appointment_interval


@dataclass(frozen=True)
class Reservation:
    kind: str
    start: datetime
    end: datetime
    staff_id: int
    organization_id: int


def appointment_overlap_pairs(reservations):
    doctor_ends, patient_ends = defaultdict(list), defaultdict(list)
    totals = [0, 0]
    for start, end, doctor_id, patient_id, _ in sorted(reservations):
        for position, ends in enumerate((doctor_ends[doctor_id], patient_ends[patient_id])):
            while ends and ends[0] <= start:
                heappop(ends)
            totals[position] += len(ends)
            heappush(ends, end)
    return {"doctor_pairs": totals[0], "patient_pairs": totals[1]}


def overlapping_reservations(rows_by_owner):
    for rows in rows_by_owner.values():
        active = []
        for row in sorted(rows, key=lambda item: item.start):
            active = [other for other in active if other.end > row.start]
            for other in active:
                yield other, row
            active.append(row)


def summarize_staff_conflicts(staff_reservations):
    conflicts = Counter()
    care = {"appointment", "home_care"}
    for left, right in overlapping_reservations(staff_reservations):
        kinds = {left.kind, right.kind}
        cross_org = left.organization_id != right.organization_id
        if "shift" in kinds and kinds.intersection(care) and not cross_org:
            continue
        pair = ":".join(sorted((left.kind, right.kind)))
        conflicts[f"{pair}:{'cross_organization' if cross_org else 'same_organization'}"] += 1
    return dict(conflicts)


def scheduling_preflight(database):
    appointments, invalid, legacy = [], 0, 0
    patient_reservations, staff_reservations = defaultdict(list), defaultdict(list)
    counts = Counter(appointment=0, home_care=0, shift=0, off_duty=0, leave=0)
    fields = (
        "doctor__user_id", "patient_id", "organization_id", "scheduled_start", "scheduled_end",
        "schedule_timezone", "appointment_date", "start_time", "end_time",
    )
    active = Appointment.objects.using(database).filter(status__in=ACTIVE_APPOINTMENTS, home_care_managed=False)
    for entry in active.select_related("doctor").only(*fields).order_by().iterator():
        start, end = appointment_interval(entry)
        counts["appointment"] += 1
        pre_utc_columns = entry.scheduled_start is None
        legacy += pre_utc_columns
        if start is None or end is None or end <= start:
            invalid += 1
            continue
        appointments.append((start, end, entry.doctor_id, entry.patient_id, pre_utc_columns))
        row = Reservation("appointment", start, end, entry.doctor.user_id, entry.organization_id)
        staff_reservations[row.staff_id].append(row)
        patient_reservations[entry.patient_id].append(row)

    home = active_homecare_reservations(timezone.now()).using(database).order_by().values_list(
        "professional_id", "visit__patient_id", "visit__organization_id", "starts_at", "ends_at", "blocked_from", "blocked_until",
    )
    for staff_id, patient_id, organization_id, start, end, blocked_from, blocked_until in home.iterator():
        counts["home_care"] += 1
        staff_reservations[staff_id].append(Reservation("home_care", blocked_from, blocked_until, staff_id, organization_id))
        patient_reservations[patient_id].append(Reservation("home_care", start, end, staff_id, organization_id))

    interval_fields = ("staff_id", "organization_id", "starts_at", "ends_at")
    shifts = active_roster_assignments(StaffShift.objects.using(database).filter(cancelled_at__isnull=True))
    for staff_id, organization_id, start, end, kind in shifts.order_by().values_list(*interval_fields, "kind").iterator():
        kind = "off_duty" if kind == StaffShift.Kind.OFF_DUTY else "shift"
        counts[kind] += 1
        staff_reservations[staff_id].append(Reservation(kind, start, end, staff_id, organization_id))
    leave = active_roster_assignments(StaffLeave.objects.using(database).filter(status=StaffLeave.Status.APPROVED))
    for staff_id, organization_id, start, end in leave.order_by().values_list(*interval_fields).iterator():
        counts["leave"] += 1
        staff_reservations[staff_id].append(Reservation("leave", start, end, staff_id, organization_id))

    patient_conflicts = Counter()
    for left, right in overlapping_reservations(patient_reservations):
        patient_conflicts[":".join(sorted((left.kind, right.kind)))] += 1
    result = {
        "active_reservations": counts["appointment"],
        "legacy_reservations": legacy,
        "unusable_intervals": invalid,
        "all_active_overlaps": appointment_overlap_pairs(appointments),
        "canonical_active_overlaps": appointment_overlap_pairs(row for row in appointments if not row[-1]),
        "active_by_source": dict(counts),
        "staff_conflicts": summarize_staff_conflicts(staff_reservations),
        "patient_conflicts": dict(patient_conflicts),
    }
    if connections[database].vendor == "postgresql":
        with connections[database].cursor() as cursor:
            cursor.execute("SELECT installed_version IS NOT NULL FROM pg_available_extensions WHERE name = %s", ["btree_gist"])
            extension = cursor.fetchone()
        result["btree_gist"] = "unavailable" if not extension else "installed" if extension[0] else "available"
    return result
