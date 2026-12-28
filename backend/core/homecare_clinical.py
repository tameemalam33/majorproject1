from zoneinfo import ZoneInfo

from .clinical_services import active_clinician_memberships, log_audit_event
from .models import Appointment, AuditLog, CareTask, ConsultationDraft, DoctorProfile, NurseProfile, User
from .notifications import notify
from .scheduling import SchedulingError


def open_managed_encounter(visit, actor):
    """Project the identity-confirmed visit into the existing clinical record system."""
    if visit.clinical_appointment_id:
        raise SchedulingError("This Home Care encounter has already started.", 409)
    doctor_user = actor if actor.role == User.Role.DOCTOR else visit.assessor
    doctor = DoctorProfile.objects.filter(user=doctor_user, is_verified=True, user__is_active=True).first()
    if doctor is None or not active_clinician_memberships(doctor.user, User.Role.DOCTOR).filter(
        organization_id=visit.organization_id,
    ).exists():
        raise SchedulingError("A verified Home Care clinician is required.", 409)
    assignment = visit.current_assignment
    zone = ZoneInfo(visit.organization.scheduling_timezone)
    left, right = assignment.starts_at.astimezone(zone), assignment.ends_at.astimezone(zone)
    if left.date() != right.date() or left.time() >= right.time():
        raise SchedulingError("The Home Care visit must finish on its service date.", 409)
    appointment = Appointment.objects.create(
        patient_id=visit.patient_id, organization_id=visit.organization_id, doctor=doctor,
        appointment_date=left.date(), start_time=left.time(), end_time=right.time(),
        scheduled_start=assignment.starts_at, scheduled_end=assignment.ends_at, schedule_timezone=str(zone),
        visit_type=Appointment.VisitType.HOME, home_care_managed=True, status=Appointment.Status.CONFIRMED,
        patient_name=visit.patient_name, patient_age=visit.patient_age, patient_gender=visit.patient_gender,
        patient_phone="", reason_for_visit="Organization-managed Home Care",
    )
    if actor.role == User.Role.NURSE:
        nurse = NurseProfile.objects.get(user=actor, is_verified=True)
        CareTask.objects.create(
            appointment=appointment, organization_id=visit.organization_id, assigned_nurse=nurse,
            assigned_by=visit.assessor, patient_name=visit.patient_name,
            task_description="Authorized Home Care visit", instructions=visit.clinical_instructions,
        )
    visit.clinical_appointment = appointment


def complete_managed_encounter(visit, actor, request, draft_version=None):
    from .connected_services import draft_data, finalize_draft
    from .serializers import ConsultationNoteSerializer

    appointment = Appointment.objects.select_for_update(of=("self",)).filter(
        pk=visit.clinical_appointment_id, home_care_managed=True, status=Appointment.Status.CONFIRMED,
    ).first()
    if appointment is None:
        raise SchedulingError("There is no active Home Care clinical encounter.", 409)
    result = {"status": Appointment.Status.COMPLETED}
    if actor.role == User.Role.DOCTOR:
        draft = ConsultationDraft.objects.filter(appointment=appointment).first()
        if draft is None or draft_version != draft.version or draft.final_note_id:
            raise SchedulingError("Save or reload the consultation draft before completing the visit.", 409)
        if not all(field.strip() for field in (draft.symptoms, draft.diagnosis, draft.treatment_plan)):
            raise SchedulingError("Record symptoms, diagnosis and a treatment plan.", 400)
        note = finalize_draft(appointment, draft)
        log_audit_event(
            AuditLog.Action.CONSULTATION_COMPLETE, actor=actor, organization=visit.organization,
            target_model="ConsultationNote", target_id=note.pk, request=request,
        )
        result.update(draft=draft_data(draft), note=ConsultationNoteSerializer(note).data)
    else:
        task = CareTask.objects.filter(appointment=appointment, assigned_nurse__user=actor).first()
        if task is None or task.status != CareTask.Status.COMPLETED:
            raise SchedulingError("Complete the authorized care task before closing the visit.", 409)
        if not task.notes.strip():
            raise SchedulingError("Record your visit observations before closing the visit.", 409)
        if visit.medication_order_id and not hasattr(visit.medication_order, "administration"):
            raise SchedulingError("Record the medication administration outcome before closing the visit.", 409)
        appointment.status = Appointment.Status.COMPLETED
        appointment.save(update_fields=["status", "updated_at"])
    notify(visit.patient_id, "MEDICAL_RECORD_UPDATED", appointment.pk, f"home-care:{visit.pk}")
    return result


def may_write_appointment(appointment, actor):
    """For managed visits, permit clinical mutations only during the authorized visit."""
    if not appointment.home_care_managed:
        return True
    from .homecare_services import current_homecare_professional

    visit = getattr(appointment, "home_care_visit", None)
    return (
        visit is not None and visit.state == "IN_PROGRESS"
        and appointment.status == Appointment.Status.CONFIRMED
        and current_homecare_professional(visit, actor)
    )
