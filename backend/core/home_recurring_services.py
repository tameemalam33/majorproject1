from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Exists, F, OuterRef
from django.utils import timezone

from .clinical_services import active_clinician_memberships, log_audit_event
from .home_catalogue_services import coverage_for_address, eligible_home_care_memberships, estimate_for, service_is_open
from .home_recurring_models import HomeCareOccurrence, HomeCarePlan
from .homecare_models import HomeCareAssignment, HomeCareVisit
from .models import AuditLog, Organization, User
from .notifications import notify
from .scheduling import SchedulingError, local_instant, lock_schedule_accounts


LOOKAHEAD = timedelta(days=7)
RECHECK_INTERVAL = timedelta(hours=1)
ACTIVE_VISIT_STATES = (
    HomeCareVisit.State.SCHEDULED, HomeCareVisit.State.EN_ROUTE, HomeCareVisit.State.ARRIVED,
    HomeCareVisit.State.IN_PROGRESS,
)
TERMINAL_VISIT_STATES = (
    HomeCareVisit.State.COMPLETED, HomeCareVisit.State.CANCELLED,
    HomeCareVisit.State.REJECTED, HomeCareVisit.State.MISSED,
)


def can_authorize_recurring(doctor, organization_id):
    return active_clinician_memberships(doctor, User.Role.DOCTOR).filter(organization_id=organization_id).exists()


def coverage_and_estimate(source):
    service = source.service
    if (
        not source.patient.is_active or source.patient.role != User.Role.PATIENT
        or not service.is_active or not service.recurring_eligible
        or service.organization_id != source.organization_id
        or source.organization.verification_status != Organization.VerificationStatus.APPROVED
    ):
        return None, None
    coverage = coverage_for_address(source.organization_id, source.locality, source.postal_code)
    return (coverage, estimate_for(service, coverage)) if coverage else (None, None)


def authorized_source(source, author, end_date):
    return (
        source.assessor_id == author.pk and source.approved_at is not None
        and source.recurring_requested and source.authorization_until is not None
        and end_date <= source.authorization_until
        and source.state not in (HomeCareVisit.State.REJECTED, HomeCareVisit.State.CANCELLED, HomeCareVisit.State.MISSED,
                                 HomeCareVisit.State.CLARIFICATION)
        and can_authorize_recurring(author, source.organization_id)
    )


def build_occurrences(data, service, zone, now):
    duration = timedelta(minutes=service.duration_minutes)
    count_days = (data["end_date"] - data["start_date"]).days + 1
    rows = []
    for offset in range(count_days):
        day = data["start_date"] + timedelta(days=offset)
        if day.isoweekday() not in data["weekdays"]:
            continue
        for clock in data["visit_times"]:
            instant = local_instant(day, clock, zone)
            if instant is None:
                raise SchedulingError("Choose times that exist unambiguously throughout the treatment period.")
            if instant <= now:
                raise SchedulingError("All preferred visits must be in the future.")
            if not service_is_open(service, instant, instant + duration):
                raise SchedulingError("Choose recurring times within the service operating hours.")
            if len(rows) == 500:
                raise SchedulingError("A recurring plan can have up to 500 preferred visits.")
            rows.append(HomeCareOccurrence(
                planned_date=day, planned_time=clock, preferred_start=instant,
                next_check_at=max(now, instant - LOOKAHEAD),
            ))
    if not rows:
        raise SchedulingError("Choose at least one visit date and time in the authorized period.")
    rows.sort(key=lambda row: row.preferred_start)
    if any(left.preferred_start + duration > right.preferred_start for left, right in zip(rows, rows[1:])):
        raise SchedulingError("Preferred visits in the recurring plan overlap.")
    return rows


def plan_event(request, actor, plan):
    source = plan.source_visit
    log_audit_event(
        AuditLog.Action.HOME_CARE_PLAN, actor=actor, organization=source.organization,
        target_model="HomeCarePlan", target_id=plan.pk, request=request,
    )
    if actor.pk != source.patient_id:
        notify(source.patient_id, "HOME_CARE_PLAN", plan.pk, plan.version)


def generated_visit(source, coverage, occurrence, estimate):
    needs_new_order = source.service.requires_medication_order
    return HomeCareVisit(
        patient_id=source.patient_id, organization_id=source.organization_id, service=source.service, coverage=coverage,
        assessor=None if needs_new_order else source.assessor,
        patient_name=source.patient_name, patient_age=source.patient_age, patient_gender=source.patient_gender,
        contact_phone=source.contact_phone, address=source.address, locality=source.locality, postal_code=source.postal_code,
        reason=source.reason, preferred_start=occurrence.preferred_start, recurring_requested=False,
        state=HomeCareVisit.State.REQUESTED if needs_new_order else HomeCareVisit.State.AWAITING_ASSIGNMENT,
        approved_at=None if needs_new_order else source.approved_at, authorization_until=source.authorization_until,
        clinical_instructions="" if needs_new_order else source.clinical_instructions, requested_estimate=estimate,
    )


def generate_due_occurrences(*, limit, now):
    from .homecare_scheduling import homecare_candidates

    due = HomeCareOccurrence.objects.filter(
        status=HomeCareOccurrence.Status.PENDING, plan__status=HomeCarePlan.Status.ACTIVE,
        next_check_at__lte=now,
    ).order_by("next_check_at", "pk")
    identifiers = list(due.values_list("pk", "plan_id", "plan__authorized_by_id", "plan__source_visit__patient_id")[:limit])
    processed = created = 0
    for occurrence_id, plan_id, author_id, patient_id in identifiers:
        with transaction.atomic():
            accounts = lock_schedule_accounts(author_id, patient_id)
            plan = HomeCarePlan.objects.select_for_update(of=("self",)).filter(
                pk=plan_id, status=HomeCarePlan.Status.ACTIVE,
            ).first()
            if plan is None:
                continue
            occurrence = due.select_for_update(of=("self",)).filter(pk=occurrence_id).first()
            if occurrence is None:
                continue
            processed += 1
            if occurrence.preferred_start <= now:
                occurrence.status = HomeCareOccurrence.Status.MISSED
                occurrence.save(update_fields=["status"])
                notify(patient_id, "HOME_CARE_PLAN", plan.pk, f"missed-{occurrence.pk}")
                continue
            source = HomeCareVisit.objects.select_related("organization", "service", "assessor", "patient").get(pk=plan.source_visit_id)
            coverage, estimate = coverage_and_estimate(source)
            blocked = ""
            if author_id not in accounts or not authorized_source(source, accounts[author_id], plan.end_date):
                blocked = "CLINICAL_REVIEW"
            elif coverage is None:
                blocked = "SERVICE_UNAVAILABLE"
            elif estimate != plan.estimate:
                blocked = "ESTIMATE_CHANGED"
            else:
                visit = generated_visit(source, coverage, occurrence, estimate)
                try:
                    if not homecare_candidates(visit, occurrence.preferred_start):
                        blocked = "NO_AVAILABLE_STAFF"
                except SchedulingError:
                    blocked = "SERVICE_UNAVAILABLE"
            if blocked:
                occurrence.block_reason = blocked
                occurrence.next_check_at = min(now + RECHECK_INTERVAL, occurrence.preferred_start)
                occurrence.save(update_fields=["block_reason", "next_check_at"])
                continue
            visit.save()
            occurrence.status = HomeCareOccurrence.Status.GENERATED
            occurrence.visit = visit
            occurrence.block_reason = ""
            occurrence.save(update_fields=["status", "visit", "block_reason"])
            notify(patient_id, "HOME_CARE_UPDATE", visit.pk, "recurrence-generated")
            created += 1
    return processed, created


def send_visit_reminders(*, limit, now):
    with transaction.atomic():
        due = list(HomeCareAssignment.objects.filter(
            status=HomeCareAssignment.Status.CONFIRMED, reminder_processed_at__isnull=True,
            starts_at__gt=now, starts_at__lte=now + timedelta(days=1),
            visit__state__in=ACTIVE_VISIT_STATES, visit__current_assignment_id=F("pk"),
            visit__patient__is_active=True, visit__patient__role=User.Role.PATIENT,
            visit__organization__verification_status=Organization.VerificationStatus.APPROVED,
        ).select_related("visit__service").order_by("starts_at", "pk").select_for_update(of=("self",), skip_locked=True)[:limit])
        for assignment in due:
            notify(assignment.visit.patient_id, "HOME_CARE_REMINDER", assignment.visit_id, assignment.pk)
            if eligible_home_care_memberships(assignment.visit.service).filter(user_id=assignment.professional_id).exists():
                notify(assignment.professional_id, "HOME_CARE_REMINDER", assignment.visit_id, assignment.pk)
        if due:
            HomeCareAssignment.objects.filter(pk__in=[assignment.pk for assignment in due]).update(reminder_processed_at=now)
    return len(due)


def complete_elapsed_plans(*, limit, now):
    with transaction.atomic():
        ongoing = HomeCareOccurrence.objects.filter(plan_id=OuterRef("pk"), visit__isnull=False).exclude(
            visit__state__in=TERMINAL_VISIT_STATES,
        )
        plans = HomeCarePlan.objects.filter(
            status__in=(HomeCarePlan.Status.ACTIVE, HomeCarePlan.Status.PAUSED),
            end_date__lte=now.date(),
        ).filter(~Exists(ongoing)).order_by("end_date", "pk").select_for_update(skip_locked=True)[:limit]
        count = 0
        for plan in plans:
            if plan.end_date >= now.astimezone(ZoneInfo(plan.timezone)).date():
                continue
            plan.occurrences.filter(status=HomeCareOccurrence.Status.PENDING).update(status=HomeCareOccurrence.Status.MISSED)
            plan.status = HomeCarePlan.Status.COMPLETED
            plan.version += 1
            plan.save(update_fields=["status", "version", "updated_at"])
            count += 1
        return count
