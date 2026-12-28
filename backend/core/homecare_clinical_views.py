from django.db import transaction
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .clinical_services import active_clinician_memberships, log_audit_event
from .connected_serializers import MedicationAdministrationWriteSerializer
from .connected_services import administration_data, medication_data
from .homecare_clinical_models import HomeCareEscalation
from .homecare_models import HomeCareVisit
from .models import AuditLog, CareTask, MedicationAdministration, MedicationOrder, User
from .notifications import notify
from .views import get_active_local_user, invalid_clinical_payload


class EscalationWrite(serializers.Serializer):
    reason = serializers.CharField(max_length=1500)
    observations = serializers.CharField(max_length=4000, allow_blank=True, default="")


class EscalationResponse(serializers.Serializer):
    response_type = serializers.ChoiceField(choices=HomeCareEscalation.Response)
    response = serializers.CharField(max_length=4000)


def clinical_visit(request, visit_id, *, lock=False):
    from .homecare_services import current_homecare_professional

    actor, error = get_active_local_user(request)
    if error is not None:
        return None, None, error
    denied = Response({"error": "Home Care clinical access is unavailable."}, status=403)
    visits = HomeCareVisit.objects.filter(pk=visit_id, patient__is_active=True)
    visits = visits.filter(state__in=(HomeCareVisit.State.IN_PROGRESS, HomeCareVisit.State.COMPLETED))
    if actor.role == User.Role.PATIENT:
        visits = visits.filter(patient=actor, state=HomeCareVisit.State.COMPLETED)
    elif actor.role == User.Role.DOCTOR:
        memberships = active_clinician_memberships(actor, User.Role.DOCTOR)
        visits = visits.filter(organization_id__in=memberships.values("organization_id"))
    elif actor.role != User.Role.NURSE:
        return None, None, denied
    if lock:
        visits = visits.select_for_update(of=("self",))
    visit = visits.select_related("organization", "assessor", "clinical_appointment", "current_assignment").first()
    if visit is None or not visit.clinical_appointment_id:
        return None, None, denied
    if actor.role != User.Role.PATIENT and not (
        (actor.role == User.Role.DOCTOR and visit.assessor_id == actor.pk)
        or current_homecare_professional(visit, actor)
    ):
        return None, None, denied
    return actor, visit, None


def escalation_data(row):
    return {
        "id": row.pk, "reason": row.reason, "observations": row.observations,
        "response_type": row.response_type, "response": row.response,
        "created_at": row.created_at, "responded_at": row.responded_at,
    }


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def home_care_clinical(request, visit_id):
    actor, visit, error = clinical_visit(request, visit_id)
    if error is not None:
        return error
    tasks = CareTask.objects.filter(appointment_id=visit.clinical_appointment_id)
    if actor.role == User.Role.NURSE:
        tasks = tasks.filter(assigned_nurse__user=actor)
    task = tasks.select_related("assigned_nurse__user", "appointment__doctor__user").first()
    order = visit.medication_order if visit.medication_order_id else None
    from .homecare_services import current_homecare_professional

    return Response({
        "appointment_id": visit.clinical_appointment_id, "patient_id": visit.patient_id,
        "patient_age": visit.patient_age, "patient_gender": visit.patient_gender,
        "appointment_date": visit.clinical_appointment.appointment_date,
        "start_time": visit.clinical_appointment.start_time,
        "doctor_name": visit.clinical_appointment.doctor.user.get_full_name(),
        "can_consult": actor.role == User.Role.DOCTOR and current_homecare_professional(visit, actor),
        "nursing_task": {
            "id": task.pk, "status": task.status, "notes": task.notes, "instructions": task.instructions,
            "vitals": task.vitals, "doctor_name": task.appointment.doctor.user.get_full_name(),
            "recorded_by": task.assigned_nurse.user.get_full_name() if task.assigned_nurse_id else "",
        } if task else None,
        "medication": medication_data(order) if order else None,
        "escalations": [
            {**escalation_data(row), "can_respond": row.clinician_id == actor.pk and not row.responded_at}
            for row in visit.escalations.all()[:50]
        ] if actor.role in (User.Role.DOCTOR, User.Role.NURSE) else [],
    })


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def home_care_administration(request, visit_id):
    actor, visit, error = clinical_visit(request, visit_id, lock=True)
    if error is not None:
        return error
    from .homecare_services import current_homecare_professional

    if not current_homecare_professional(visit, actor) or actor.role != User.Role.NURSE:
        return Response({"error": "Only the assigned nurse can record this outcome."}, status=403)
    if visit.state != HomeCareVisit.State.IN_PROGRESS or not visit.identity_confirmed_at:
        return Response({"error": "Start the identity-confirmed visit before recording an outcome."}, status=409)
    if set(request.data) - {"status", "administered_at", "observations"}:
        return Response({"error": "Record an outcome against the existing medication order."}, status=400)
    payload = MedicationAdministrationWriteSerializer(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    order = MedicationOrder.objects.select_for_update(of=("self",)).filter(
        pk=visit.medication_order_id, prescription__patient_id=visit.patient_id,
        prescription__organization_id=visit.organization_id,
    ).first()
    if order is None:
        return Response({"error": "An authorized medication order is required."}, status=409)
    administered_at = payload.validated_data.get("administered_at")
    if administered_at and administered_at < visit.identity_confirmed_at:
        return Response({"error": "The administration time must be after identity confirmation."}, status=400)
    previous = MedicationAdministration.objects.filter(order=order).first()
    if previous:
        return Response({"error": "An outcome has already been recorded for this order."}, status=409)
    record = MedicationAdministration.objects.create(order=order, recorded_by=actor, **payload.validated_data)
    log_audit_event(
        AuditLog.Action.MEDICATION_ADMINISTER, actor=actor, organization=visit.organization,
        target_model="MedicationAdministration", target_id=record.pk, request=request,
    )
    return Response({"administration": administration_data(record)}, status=201)


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def home_care_escalation(request, visit_id):
    actor, visit, error = clinical_visit(request, visit_id, lock=True)
    if error is not None:
        return error
    if actor.role != User.Role.NURSE or visit.state != HomeCareVisit.State.IN_PROGRESS:
        return Response({"error": "Escalation requires an assigned nurse in an active Home Care visit."}, status=403)
    payload = EscalationWrite(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    if not visit.assessor_id or not active_clinician_memberships(visit.assessor, User.Role.DOCTOR).filter(
        organization_id=visit.organization_id,
    ).exists():
        return Response({"error": "The assessment clinician is unavailable. Contact your organization to escalate."}, status=409)
    row = HomeCareEscalation.objects.create(visit=visit, raised_by=actor, clinician=visit.assessor, **payload.validated_data)
    notify(visit.assessor_id, "HOME_CARE_ESCALATION", visit.pk, f"raised:{row.pk}")
    log_audit_event(
        AuditLog.Action.HOME_CARE_ESCALATION, actor=actor, organization=visit.organization,
        target_model="HomeCareEscalation", target_id=row.pk, request=request,
    )
    return Response({"escalation": escalation_data(row)}, status=201)


@never_cache
@api_view(["PATCH"])
@permission_classes([AllowAny])
@transaction.atomic
def home_care_escalation_response(request, visit_id, escalation_id):
    actor, visit, error = clinical_visit(request, visit_id, lock=True)
    if error is not None:
        return error
    if actor.role != User.Role.DOCTOR:
        return Response({"error": "Only the authorized clinician can respond."}, status=403)
    row = visit.escalations.filter(pk=escalation_id, clinician=actor).first()
    if row is None:
        return Response({"error": "Escalation not found."}, status=404)
    payload = EscalationResponse(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    if row.responded_at:
        return Response({"error": "This escalation already has a recorded response."}, status=409)
    row.response_type = payload.validated_data["response_type"]
    row.response = payload.validated_data["response"]
    row.responded_at = timezone.now()
    row.save(update_fields=["response_type", "response", "responded_at"])
    notify(row.raised_by_id, "HOME_CARE_ESCALATION", visit.pk, f"responded:{row.pk}")
    log_audit_event(
        AuditLog.Action.HOME_CARE_ESCALATION, actor=actor, organization=visit.organization,
        target_model="HomeCareEscalation", target_id=row.pk, request=request,
    )
    return Response({"escalation": escalation_data(row)})
