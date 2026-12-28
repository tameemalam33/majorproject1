from datetime import timedelta

from django.db import connection, transaction
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .clinical_services import log_audit_event
from .home_catalogue_models import HomeCareEligibility
from .home_catalogue_services import eligible_home_care_memberships, estimate_for
from .homecare_models import HomeCareAssignment, HomeCareClarification, HomeCareVisit
from .homecare_scheduling import PENDING_ASSIGNMENT_STATES, homecare_candidates, visit_window
from .models import AuditLog, MedicationOrder, Organization, OrganizationMembership, User
from .notifications import notify
from .organization_operations_services import lock_approved_organization
from .roster_services import active_memberships, eligible_memberships
from .scheduling import SchedulingError, lock_schedule_accounts, organization_zone


State = HomeCareVisit.State
AssignmentStatus = HomeCareAssignment.Status
COORDINATORS = (User.Role.ORGANIZATION_ADMIN, User.Role.RECEPTIONIST)
PROFESSIONALS = (User.Role.DOCTOR, User.Role.NURSE)
ASSIGNABLE = (State.AWAITING_ASSIGNMENT, *PENDING_ASSIGNMENT_STATES, State.SCHEDULED)
TERMINAL = (State.REJECTED, State.CANCELLED, State.MISSED, State.COMPLETED)
PERFORMANCE_STATES = (State.SCHEDULED, State.EN_ROUTE, State.ARRIVED, State.IN_PROGRESS)


def display_name(user):
    return user.get_full_name() or user.username


def current_homecare_professional(visit, actor):
    assignment = visit.current_assignment
    return bool(
        assignment and assignment.status == AssignmentStatus.CONFIRMED and assignment.professional_id == actor.pk
        and eligible_home_care_memberships(visit.service).filter(user_id=actor.pk).exists()
    )


def doctor_authorized(visit, user_id):
    return eligible_memberships(visit.organization_id).filter(user_id=user_id, role=User.Role.DOCTOR).exists()


def visit_scope(actor, organization_id=None):
    query = HomeCareVisit.objects.all()
    if actor.role == User.Role.PATIENT:
        return query.filter(patient=actor)
    memberships = OrganizationMembership.objects.filter(
        organization__verification_status=Organization.VerificationStatus.APPROVED, is_active=True,
        user__is_active=True,
    )
    if organization_id is not None:
        memberships = memberships.filter(organization_id=organization_id)
    facilities = memberships.filter(user=actor, role=actor.role).values("organization_id")
    query = query.filter(organization_id__in=facilities)
    if actor.role in COORDINATORS:
        return query
    if actor.role not in PROFESSIONALS:
        return query.none()
    profile = getattr(actor, "doctor_profile" if actor.role == User.Role.DOCTOR else "nurse_profile", None)
    if not profile or not profile.is_verified:
        return query.none()
    qualification_relation = "doctor_profile" if actor.role == User.Role.DOCTOR else "nurse_profile"
    active_eligibility = HomeCareEligibility.objects.filter(
        service_id=OuterRef("service_id"), membership__organization_id=OuterRef("organization_id"),
        membership__user=actor, membership__user__role=actor.role, membership__user__is_active=True,
        membership__role=actor.role, membership__is_active=True, is_active=True, service__is_active=True,
        service__professional_role=actor.role, requirements_snapshot=F("service__qualification_requirements"),
        qualification_snapshot=F(f"membership__user__{qualification_relation}__qualification"),
        **{f"membership__user__{qualification_relation}__is_verified": True},
    )
    relevant = Q(current_assignment__professional=actor) & Q(Exists(active_eligibility))
    if actor.role == User.Role.DOCTOR:
        relevant |= Q(assessor=actor) | Q(state=State.REQUESTED, assessor__isnull=True)
    return query.filter(relevant)


def visit_details(query):
    return query.select_related(
        "organization", "patient", "service__organization", "coverage", "assessor", "current_assignment__professional",
    )


def assignment_data(assignment):
    if assignment is None:
        return None
    return {
        "id": assignment.pk, "professional_id": assignment.professional_id,
        "professional_name": display_name(assignment.professional), "professional_role": assignment.professional.role,
        "starts_at": assignment.starts_at, "ends_at": assignment.ends_at, "expires_at": assignment.expires_at,
        "timezone": assignment.timezone, "status": assignment.status, "estimate": assignment.estimate,
        "accepted_at": assignment.accepted_at, "confirmed_at": assignment.confirmed_at,
    }


def visit_permissions(visit, actor):
    assignment = visit.current_assignment
    state = visit.state
    output = []
    if actor.role == User.Role.PATIENT:
        if state == State.CLARIFICATION:
            output.append("RESPOND")
        if state == State.AWAITING_PATIENT and assignment and assignment.expires_at > timezone.now():
            output.extend(("CONFIRM", "REJECT_PROPOSAL"))
        if state not in (*TERMINAL, State.IN_PROGRESS):
            output.append("CANCEL")
    elif actor.role in COORDINATORS:
        if state in ASSIGNABLE:
            output.append("PROPOSE")
            if state != State.SCHEDULED:
                output.append("RETURN_FOR_ASSESSMENT")
        if state in (State.UNDER_ASSESSMENT, State.CLARIFICATION) and not doctor_authorized(visit, visit.assessor_id):
            output.append("RETURN_FOR_ASSESSMENT")
        if state not in (*TERMINAL, State.IN_PROGRESS):
            output.append("CANCEL")
        if state in (State.SCHEDULED, State.EN_ROUTE, State.ARRIVED) and assignment and assignment.ends_at <= timezone.now():
            output.append("MISS")
    else:
        if actor.role == User.Role.DOCTOR and state == State.REQUESTED and visit.assessor_id is None:
            output.append("CLAIM")
        if actor.role == User.Role.DOCTOR and state == State.UNDER_ASSESSMENT and visit.assessor_id == actor.pk:
            output.extend(("CLARIFY", "APPROVE", "REJECT"))
        if assignment and assignment.professional_id == actor.pk:
            if state == State.AWAITING_PROFESSIONAL and assignment.expires_at > timezone.now():
                output.extend(("ACCEPT", "DECLINE"))
            if state == State.SCHEDULED:
                output.extend(("EN_ROUTE", "ARRIVE", "UNAVAILABLE"))
            if state == State.EN_ROUTE:
                output.extend(("ARRIVE", "UNAVAILABLE"))
            if state == State.ARRIVED:
                output.extend(("START", "UNAVAILABLE"))
            if state == State.IN_PROGRESS:
                output.append("COMPLETE")
    return output


def identity_code(visit):
    raw = salted_hmac(
        "mediqo.homecare.identity.v1", f"{visit.pk}:{visit.current_assignment_id}:{visit.patient_id}", algorithm="sha256",
    ).hexdigest()
    return f"{int(raw[:16], 16) % 1000000:06d}"


def visit_data(visit, actor, *, detail=False):
    assignment = visit.current_assignment
    patient = actor.role == User.Role.PATIENT
    assessor = actor.role == User.Role.DOCTOR and visit.assessor_id == actor.pk
    performer = actor.role in PROFESSIONALS and assignment and assignment.professional_id == actor.pk
    # Eligibility is rechecked before disclosing contact or address, even for an old assignment.
    authorized_performer = detail and performer and visit.state in PERFORMANCE_STATES and current_homecare_professional(visit, actor)
    anonymous_assessment = actor.role == User.Role.DOCTOR and visit.state == State.REQUESTED and not performer
    data = {
        "id": visit.pk, "state": visit.state, "status": visit.state, "version": visit.version,
        "organization_id": visit.organization_id, "organization_name": visit.organization.name,
        "timezone": visit.organization.scheduling_timezone,
        "service_id": visit.service_id, "service_name": visit.service.name, "professional_role": visit.service.professional_role,
        "locality": visit.locality, "postal_code": visit.postal_code, "preferred_start": visit.preferred_start,
        "recurring_requested": visit.recurring_requested, "created_at": visit.created_at, "updated_at": visit.updated_at,
        "completed_at": visit.completed_at, "assignment": assignment_data(assignment),
        "estimate": assignment.estimate if assignment else visit.requested_estimate,
        "final_charges": assignment.estimate if assignment and visit.state == State.COMPLETED else None,
        "allowed_actions": visit_permissions(visit, actor),
        "requires_medication_order": visit.service.requires_medication_order,
    }
    if not anonymous_assessment:
        data["patient_name"] = visit.patient_name
    if (patient and detail) or authorized_performer:
        data.update(address=visit.address, contact_phone=visit.contact_phone)
    if patient or assessor or authorized_performer:
        data.update(
            patient_id=visit.patient_id, patient_age=visit.patient_age, patient_gender=visit.patient_gender,
            reason=visit.reason, clinical_instructions=visit.clinical_instructions if visit.state != State.REQUESTED else "",
            clinical_appointment_id=visit.clinical_appointment_id,
        )
    if assessor:
        data.update(assessment_notes=visit.assessment_notes, authorization_until=visit.authorization_until, assessment_by_me=True)
    if detail and (patient or actor.role in COORDINATORS):
        data["assignment_history"] = [
            assignment_data(row) for row in visit.assignment_history.select_related("professional").order_by("-id")[:25]
        ]
    if detail and (patient or assessor):
        data["clarifications"] = list(visit.clarifications.order_by("id").values("actor_id", "message", "created_at")[:50])
    if (
        patient and detail and assignment and visit.state in (State.SCHEDULED, State.EN_ROUTE, State.ARRIVED)
        and visit.organization.verification_status == Organization.VerificationStatus.APPROVED
    ):
        data["identity_code"] = identity_code(visit)
    return data


def push_update(visit, actor=None, request=None, *, additional=(), coordinators=False, clinical_pool=False):
    participants = {visit.assessor_id, *additional} - {None}
    if visit.current_assignment:
        participants.add(visit.current_assignment.professional_id)
    memberships = active_memberships(visit.organization_id)
    recipients = {visit.patient_id}
    if participants:
        recipients.update(memberships.filter(user_id__in=participants).values_list("user_id", flat=True))
    if coordinators:
        recipients.update(memberships.filter(role__in=COORDINATORS).values_list("user_id", flat=True))
    if clinical_pool:
        recipients.update(eligible_memberships(visit.organization_id).filter(role=User.Role.DOCTOR).values_list("user_id", flat=True))
    if actor and actor.pk != visit.patient_id:
        recipients.discard(actor.pk)
    for recipient in sorted(item for item in recipients if item is not None):
        notify(recipient, "HOME_CARE_UPDATE", visit.pk, f"v{visit.version}")
    log_audit_event(
        AuditLog.Action.HOME_CARE_TRANSITION, actor=actor, organization=visit.organization,
        target_model="HomeCareVisit", target_id=visit.pk, request=request,
    )


def close_assignment(visit, status, now):
    assignment = visit.current_assignment
    if assignment and assignment.status in (AssignmentStatus.PROPOSED, AssignmentStatus.ACCEPTED, AssignmentStatus.CONFIRMED):
        assignment.status, assignment.closed_at = status, now
        assignment.save(update_fields=["status", "closed_at"])


def medication_order_for(visit, *, order_id, assessor_id):
    if not order_id:
        return None
    return MedicationOrder.objects.select_for_update(of=("self",)).filter(
        pk=order_id, prescription__patient_id=visit.patient_id, prescription__organization_id=visit.organization_id,
        prescription__doctor__user_id=assessor_id, administration__isnull=True,
    ).exclude(Q(authorized_home_care_visit__isnull=False) & ~Q(authorized_home_care_visit=visit)).first()


def require_live_approval(visit, window):
    if not visit.approved_at or not doctor_authorized(visit, visit.assessor_id):
        raise SchedulingError("Current clinical authorization is required.", 409)
    if visit.service.requires_medication_order and not visit.medication_order_id:
        raise SchedulingError("A clinician-authorized medication order is required.", 409)
    if visit.medication_order_id:
        order = medication_order_for(visit, order_id=visit.medication_order_id, assessor_id=visit.assessor_id)
        if order is None or (order.scheduled_at and not window.start <= order.scheduled_at < window.end):
            raise SchedulingError("The authorized medication order is unavailable for this visit time.", 409)


def require_slot(visit, starts_at, professional_id, *, current=None):
    window = visit_window(visit, starts_at)
    require_live_approval(visit, window)
    if current and (
        current.ends_at != window.end or current.travel_buffer_minutes != window.buffer_minutes
        or current.timezone != window.timezone_name
    ):
        raise SchedulingError("The service schedule changed. Ask the coordinator for a new proposal.", 409)
    if not homecare_candidates(visit, starts_at, professional_id=professional_id):
        raise SchedulingError("This professional or time is no longer available.", 409)
    return window


def clinical_assessment(visit, actor, action, values, now):
    visit.assessment_notes = values["assessment_notes"]
    visit.clinical_instructions = values["clinical_instructions"]
    if action == "REJECT":
        visit.state = State.REJECTED
        return
    order_id = values.get("medication_order_id")
    order = medication_order_for(visit, order_id=order_id, assessor_id=actor.pk)
    if (visit.service.requires_medication_order or order_id) and order is None:
        raise SchedulingError("Select an unused medication order you authorized for this patient at this organization.")
    if order and visit.service.professional_role != User.Role.NURSE:
        raise SchedulingError("Medication administration requires a nursing service.")
    until = values.get("authorization_until")
    today = now.astimezone(organization_zone(visit.organization)).date()
    if until and not today <= until <= today + timedelta(days=366):
        raise SchedulingError("The authorization end date must be within the next year.")
    if until and (not visit.recurring_requested or not visit.service.recurring_eligible):
        raise SchedulingError("This request does not support recurring clinical authorization.")
    visit.medication_order, visit.authorization_until, visit.approved_at = order, until, now
    visit.state = State.AWAITING_ASSIGNMENT


def propose(visit, actor, values, now):
    if visit.state == State.SCHEDULED and visit.current_assignment.starts_at <= now:
        raise SchedulingError("Only an upcoming visit can be replaced.", 409)
    professional_id, starts_at = values["professional_id"], values["starts_at"]
    window = require_slot(visit, starts_at, professional_id)
    close_assignment(visit, AssignmentStatus.SUPERSEDED, now)
    visit.current_assignment = HomeCareAssignment.objects.create(
        visit=visit, professional_id=professional_id, proposed_by=actor, starts_at=window.start,
        ends_at=window.end, timezone=window.timezone_name, expires_at=min(now + timedelta(minutes=30), window.start),
        travel_buffer_minutes=window.buffer_minutes, blocked_from=window.blocked_from, blocked_until=window.blocked_until,
        estimate=estimate_for(visit.service, visit.coverage),
    )
    visit.identity_attempts = 0
    visit.state = State.AWAITING_PROFESSIONAL


def proposal_decision(visit, action, values, now):
    assignment = visit.current_assignment
    if not assignment or assignment.pk != values["proposal_id"] or assignment.expires_at <= now:
        raise SchedulingError("The proposal changed or expired. Refresh the visit and try again.", 409)
    if action in ("DECLINE", "REJECT_PROPOSAL"):
        close_assignment(visit, AssignmentStatus.DECLINED, now)
        visit.current_assignment = None
        visit.state = State.AWAITING_ASSIGNMENT
        return
    require_slot(visit, assignment.starts_at, assignment.professional_id, current=assignment)
    if action == "ACCEPT":
        assignment.status, assignment.accepted_at = AssignmentStatus.ACCEPTED, now
        assignment.save(update_fields=["status", "accepted_at"])
        visit.state = State.AWAITING_PATIENT
    else:
        assignment.status, assignment.confirmed_at = AssignmentStatus.CONFIRMED, now
        assignment.save(update_fields=["status", "confirmed_at"])
        visit.state = State.SCHEDULED


def perform_visit(visit, actor, action, values, request, now):
    from .homecare_clinical import complete_managed_encounter, open_managed_encounter

    if not current_homecare_professional(visit, actor):
        raise SchedulingError("This assignment no longer authorizes care.", 403)
    assignment = visit.current_assignment
    if action == "COMPLETE":
        result = complete_managed_encounter(visit, actor, request, values.get("draft_version"))
        visit.state, visit.completed_at = State.COMPLETED, now
        return result, None
    if now >= assignment.ends_at or now < assignment.blocked_from - timedelta(minutes=30):
        raise SchedulingError("This action is outside the scheduled visit window.", 409)
    if action in ("EN_ROUTE", "ARRIVE"):
        visit.state = State.EN_ROUTE if action == "EN_ROUTE" else State.ARRIVED
        return None, None
    if now < assignment.starts_at:
        raise SchedulingError("Clinical care can start at the confirmed visit time.", 409)
    require_live_approval(visit, visit_window_for_assignment(assignment))
    if visit.identity_attempts >= 5:
        raise SchedulingError("Identity confirmation is locked. Contact the organization to arrange another visit.", 409)
    if not constant_time_compare(identity_code(visit), values["identity_code"]):
        visit.identity_attempts += 1
        visit.save(update_fields=["identity_attempts"])
        return None, SchedulingError("The patient verification code did not match.", 400)
    visit.identity_confirmed_at = now
    open_managed_encounter(visit, actor)
    visit.state = State.IN_PROGRESS
    return None, None


def visit_window_for_assignment(assignment):
    from .homecare_scheduling import VisitWindow

    return VisitWindow(assignment.starts_at, assignment.ends_at, assignment.blocked_from, assignment.blocked_until,
                       assignment.timezone, assignment.travel_buffer_minutes)


def transition(visit, actor, values, request):
    action, now = values["action"], timezone.now()
    previous_staff = visit.current_assignment.professional_id if visit.current_assignment else None
    if visit.version != values["version"]:
        raise SchedulingError("The visit changed. Refresh it and try again.", 409)
    if action not in visit_permissions(visit, actor):
        raise SchedulingError("This action is unavailable for the current visit or role.", 409)
    if action == "CLAIM":
        visit.assessor, visit.state = actor, State.UNDER_ASSESSMENT
    elif action in ("CLARIFY", "RESPOND"):
        if visit.clarifications.count() >= 50:
            raise SchedulingError("The clarification limit was reached for this request.", 409)
        HomeCareClarification.objects.create(visit=visit, actor=actor, message=values["message"])
        visit.state = State.CLARIFICATION if action == "CLARIFY" else State.UNDER_ASSESSMENT
    elif action in ("APPROVE", "REJECT"):
        clinical_assessment(visit, actor, action, values, now)
    elif action == "PROPOSE":
        propose(visit, actor, values, now)
    elif action in ("ACCEPT", "DECLINE", "CONFIRM", "REJECT_PROPOSAL"):
        proposal_decision(visit, action, values, now)
    elif action in ("CANCEL", "MISS", "UNAVAILABLE", "RETURN_FOR_ASSESSMENT"):
        close_assignment(visit, AssignmentStatus.CANCELLED, now)
        if action in ("UNAVAILABLE", "RETURN_FOR_ASSESSMENT"):
            visit.current_assignment = None
        if action == "RETURN_FOR_ASSESSMENT":
            visit.assessor, visit.approved_at, visit.authorization_until, visit.medication_order = None, None, None, None
            visit.state = State.REQUESTED
        else:
            visit.state = {"CANCEL": State.CANCELLED, "MISS": State.MISSED, "UNAVAILABLE": State.AWAITING_ASSIGNMENT}[action]
    result = None
    if action in ("EN_ROUTE", "ARRIVE", "START", "COMPLETE"):
        result, error = perform_visit(visit, actor, action, values, request, now)
        if error is not None:
            return None, error
    visit.version += 1
    visit.save()
    push_update(visit, actor, request, additional=(previous_staff,), coordinators=True, clinical_pool=action == "RETURN_FOR_ASSESSMENT")
    return result, None


def expire_homecare_reservations(*, limit=100):
    now = timezone.now()
    pending = HomeCareVisit.objects.filter(state__in=PENDING_ASSIGNMENT_STATES, current_assignment__expires_at__lte=now)
    keys = list(pending.order_by("current_assignment__expires_at", "pk").values_list(
        "pk", "patient_id", "current_assignment__professional_id",
    )[:limit])
    processed = 0
    for visit_id, patient_id, provider_id in keys:
        with transaction.atomic():
            lock_schedule_accounts(patient_id, provider_id)
            visit = visit_details(pending.filter(
                pk=visit_id, current_assignment__professional_id=provider_id,
            )).select_for_update(of=("self",)).first()
            if visit is None:
                continue
            close_assignment(visit, AssignmentStatus.EXPIRED, now)
            visit.current_assignment = None
            visit.state = State.AWAITING_ASSIGNMENT
            visit.version += 1
            visit.save(update_fields=["current_assignment", "state", "version", "updated_at"])
            push_update(visit, additional=(provider_id,), coordinators=True)
            processed += 1
    return processed


def lock_visit_for_update(actor, visit_id, organization_id, next_staff=None, *, requires_approved=True):
    scope = visit_scope(actor, organization_id).filter(pk=visit_id)
    ids = scope.values_list(
        "organization_id", "patient_id", "assessor_id", "current_assignment__professional_id",
    ).first()
    if ids is None:
        raise SchedulingError("Home Care visit unavailable.", 404)
    site, patient_id, assessor_id, provider_id = ids
    accounts = lock_schedule_accounts(*(pk for pk in (actor.pk, patient_id, assessor_id, provider_id, next_staff) if pk is not None))
    current_actor = accounts.get(actor.pk)
    if current_actor is None or not current_actor.is_active or current_actor.role != actor.role:
        raise SchedulingError("Home Care visit unavailable.", 403)
    # Coordinators change eligibility under these same staff and facility locks.
    organization = lock_approved_organization(site) if requires_approved else Organization.objects.select_for_update(
        no_key=connection.vendor == "postgresql",
    ).filter(pk=site).first()
    if organization is None:
        raise SchedulingError("The organization is unavailable for Home Care.", 409)
    visit = visit_details(visit_scope(current_actor, organization_id).filter(pk=visit_id)).select_for_update(of=("self",)).first()
    if visit is None or (visit.assessor_id, getattr(visit.current_assignment, "professional_id", None)) != (assessor_id, provider_id):
        raise SchedulingError("The visit changed. Refresh it and try again.", 409)
    return visit, current_actor
