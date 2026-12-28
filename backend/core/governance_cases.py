from django.db import IntegrityError, transaction
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .governance_cases_models import GovernanceCase, GovernanceCaseEvent
from .models import AuditLog, Organization, OrganizationMembership
from .notifications import notify
from .patient_hub_models import ComplaintUpdate, PatientComplaint
from .platform_access import PlatformPermission, platform_admins_with, require_platform
from .queue_models import InAppNotification
from .views import admin_page, get_authenticated_organization_admin, invalid_clinical_payload


Case = GovernanceCase
Event = GovernanceCaseEvent.Kind
Status = Case.Status
ORG_EVENTS = (Event.ORGANIZATION_REQUESTED, Event.ORGANIZATION_RESPONDED)


class CaseFilter(serializers.Serializer):
    category = serializers.ChoiceField(choices=Case.Category, required=False)
    status = serializers.ChoiceField(choices=Status, required=False)
    priority = serializers.ChoiceField(choices=Case.Priority, required=False)


class NewCase(serializers.Serializer):
    category = serializers.ChoiceField(choices=Case.Category)
    priority = serializers.ChoiceField(choices=Case.Priority, default=Case.Priority.ROUTINE)
    subject = serializers.CharField(max_length=150)
    description = serializers.CharField(max_length=4000)
    complaint_id = serializers.IntegerField(min_value=1, required=False)
    organization_id = serializers.IntegerField(min_value=1, required=False)


class CaseAction(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    action = serializers.ChoiceField(choices=[
        "ASSIGN", "CLASSIFY", "INVESTIGATE", "REQUEST_ORGANIZATION", "ESCALATE", "RESOLVE",
    ])
    reviewer_id = serializers.IntegerField(min_value=1, required=False)
    category = serializers.ChoiceField(choices=Case.Category, required=False)
    priority = serializers.ChoiceField(choices=Case.Priority, required=False)
    message = serializers.CharField(max_length=4000, allow_blank=True, default="")
    patient_message = serializers.CharField(max_length=1000, allow_blank=True, default="")

    def validate(self, data):
        action = data["action"]
        required = {"ASSIGN": ("reviewer_id",), "CLASSIFY": ("category", "priority"),
                    "REQUEST_ORGANIZATION": ("message",), "ESCALATE": ("message",), "RESOLVE": ("message",)}
        if missing := [field for field in required.get(action, ()) if not data.get(field)]:
            raise serializers.ValidationError({field: "Required for this action." for field in missing})
        if data["patient_message"] and action not in ("INVESTIGATE", "RESOLVE"):
            raise serializers.ValidationError({"patient_message": "Send a patient update during investigation or resolution."})
        return data


class OrganizationResponse(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    message = serializers.CharField(max_length=2000)


def case_summary(row, *, show_subject):
    return {
        "id": row.pk, "subject": row.subject if show_subject else "", "category": row.category,
        "status": row.status, "priority": row.priority, "version": row.version, "reviewer_id": row.reviewer_id,
        "organization_id": row.organization_id if show_subject else None,
        "organization_name": row.organization.name if show_subject and row.organization_id else "",
        "complaint_id": row.complaint_id if show_subject else None, "updated_at": row.updated_at,
    }


def case_details(row):
    return {
        **case_summary(row, show_subject=True), "description": row.description,
        "events": list(row.events.order_by("-id").values("id", "kind", "message", "actor_id", "created_at")[:100]),
    }


def organization_case_details(row):
    return {
        "id": row.pk, "status": row.status, "version": row.version,
        "events": list(row.events.filter(kind__in=ORG_EVENTS).order_by("-id").values("id", "kind", "message", "created_at")[:50]),
    }


def record_case_event(row, actor, kind, message=""):
    event = GovernanceCaseEvent.objects.create(case=row, actor=actor, kind=kind, message=message)
    AuditLog.objects.create(
        action=AuditLog.Action.PLATFORM_CASE_CHANGE, actor=actor, actor_role=actor.role,
        organization=row.organization, target_model="GovernanceCase", target_id=str(row.pk),
    )
    if row.reviewer_id and row.reviewer_id != actor.pk:
        notify(row.reviewer_id, InAppNotification.Kind.PLATFORM_CASE_UPDATE, row.pk, event.pk)
    if kind == Event.ORGANIZATION_REQUESTED:
        recipients = OrganizationMembership.objects.filter(
            organization_id=row.organization_id, role="ORGANIZATION_ADMIN", user__role="ORGANIZATION_ADMIN",
            is_active=True, user__is_active=True,
        ).values_list("user_id", flat=True)
        for recipient in recipients:
            notify(recipient, InAppNotification.Kind.PLATFORM_CASE_UPDATE, row.pk, event.pk)


def create_care_review(actor, review_key, organization=None):
    filters = {"review_key": review_key}
    row = Case.objects.exclude(status=Status.RESOLVED).filter(**filters).first()
    if row is None:
        row = Case.objects.create(
            **filters, organization=organization, opened_by=actor, category=Case.Category.CLINICAL_SAFETY,
            priority=Case.Priority.URGENT, status=Status.ESCALATED, subject="Care handoff required",
            description="An organization suspension or professional withdrawal is awaiting a human care handoff review.",
        )
        record_case_event(row, actor, Event.OPENED)
        for reviewer_id in platform_admins_with(PlatformPermission.CASES).values_list("pk", flat=True):
            notify(reviewer_id, InAppNotification.Kind.PLATFORM_CASE_UPDATE, row.pk, "handoff")
    return row


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
@transaction.atomic
def platform_cases(request):
    actor, error = require_platform(request, PlatformPermission.CASES, lock=request.method == "POST")
    if error is not None:
        return error
    if request.method == "GET":
        filters = CaseFilter(data=request.query_params)
        if not filters.is_valid():
            return invalid_clinical_payload(filters)
        rows, page = admin_page(Case.objects.select_related("organization").filter(**filters.validated_data).order_by("-pk"), request)
        return Response({
            "cases": [case_summary(row, show_subject=row.reviewer_id == actor.pk) for row in rows], **page,
        })
    payload = NewCase(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    values = payload.validated_data
    complaint_id = values.pop("complaint_id", None)
    organization_id = values.pop("organization_id", None)
    if complaint_id:
        complaint = PatientComplaint.objects.select_related("appointment").filter(pk=complaint_id).first()
        if complaint is None or organization_id not in (None, complaint.appointment.organization_id):
            return Response({"error": "Complaint unavailable."}, status=404)
        organization_id = complaint.appointment.organization_id
    if organization_id and not Organization.objects.filter(pk=organization_id).exists():
        return Response({"error": "Organization unavailable."}, status=404)
    try:
        with transaction.atomic():
            row = Case.objects.create(**values, organization_id=organization_id, complaint_id=complaint_id,
                                      opened_by=actor, reviewer=actor)
    except IntegrityError:
        return Response({"error": "A platform case already exists for this complaint."}, status=409)
    record_case_event(row, actor, Event.OPENED)
    return Response({"case": case_details(row)}, status=201)


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def case_reviewers(request):
    _, error = require_platform(request, PlatformPermission.CASES)
    if error is not None:
        return error
    reviewers, page = admin_page(platform_admins_with(PlatformPermission.CASES).order_by("username", "pk"), request)
    return Response({"reviewers": [{"id": user.pk, "name": user.get_full_name() or user.username} for user in reviewers], **page})


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def platform_complaint_queue(request):
    _, error = require_platform(request, PlatformPermission.CASES)
    if error is not None:
        return error
    rows, page = admin_page(PatientComplaint.objects.filter(governancecase__isnull=True).order_by("-pk").values(
        "id", "status", "created_at", "appointment__organization_id",
    ), request)
    return Response({"complaints": list(rows), **page})


@never_cache
@api_view(["GET", "PATCH"])
@permission_classes([AllowAny])
@transaction.atomic
def platform_case(request, case_id):
    actor, error = require_platform(request, PlatformPermission.CASES, lock=request.method == "PATCH")
    if error is not None:
        return error
    rows = Case.objects.select_related("organization")
    if request.method == "GET":
        row = rows.filter(pk=case_id, reviewer=actor).first()
        if row is None:
            return Response({"error": "Case details unavailable."}, status=404)
        details = case_details(row)
        if row.complaint_id:
            complaint = row.complaint
            details["complaint"] = {"subject": complaint.subject, "description": complaint.description, "status": complaint.status}
        return Response({"case": details})

    payload = CaseAction(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    values = payload.validated_data
    action = values["action"]
    row = rows.select_for_update(of=("self",)).filter(pk=case_id).first()
    if row is None:
        return Response({"error": "Case unavailable."}, status=404)
    eligible_reviewers = platform_admins_with(PlatformPermission.CASES)
    reviewer_active = row.reviewer_id and eligible_reviewers.filter(pk=row.reviewer_id).exists()
    if row.reviewer_id != actor.pk and (action != "ASSIGN" or reviewer_active):
        return Response({"error": "Case details unavailable."}, status=404)
    if row.version != values["version"] or row.status == Status.RESOLVED:
        return Response({"error": "The case changed or is closed. Reload the case."}, status=409)

    message = values["message"]
    if action == "ASSIGN":
        reviewer = eligible_reviewers.filter(pk=values["reviewer_id"]).first()
        if reviewer is None:
            return Response({"error": "Select an authorized reviewer."}, status=400)
        row.reviewer, event = reviewer, Event.ASSIGNED
    elif action == "CLASSIFY":
        row.category, row.priority, event = values["category"], values["priority"], Event.CLASSIFIED
    else:
        if action == "REQUEST_ORGANIZATION" and (row.organization_id is None or row.organization.verification_status != "APPROVED"):
            return Response({"error": "An active organization is required for a response."}, status=409)
        row.status, event = {
            "INVESTIGATE": (Status.INVESTIGATING, Event.INVESTIGATED),
            "REQUEST_ORGANIZATION": (Status.AWAITING_ORGANIZATION, Event.ORGANIZATION_REQUESTED),
            "ESCALATE": (Status.ESCALATED, Event.ESCALATED),
            "RESOLVE": (Status.RESOLVED, Event.RESOLVED),
        }[action]

    patient_message = values["patient_message"]
    if patient_message and not row.complaint_id:
        return Response({"error": "A linked patient complaint is required to send a patient update."}, status=400)
    row.version += 1
    row.save(update_fields=["reviewer", "category", "priority", "status", "version", "updated_at"])
    record_case_event(row, actor, event, message)
    if patient_message:
        complaint = PatientComplaint.objects.select_for_update().get(pk=row.complaint_id)
        if complaint.status != PatientComplaint.Status.RESOLVED:
            complaint.status = (PatientComplaint.Status.RESOLVED if action == "RESOLVE" else PatientComplaint.Status.IN_REVIEW)
            complaint.save(update_fields=["status", "updated_at"])
        update = ComplaintUpdate.objects.create(complaint=complaint, actor=actor, status=complaint.status, message=patient_message)
        notify(complaint.appointment.patient_id, InAppNotification.Kind.COMPLAINT_UPDATED, complaint.pk, update.pk)
    return Response({"case": case_details(row) if row.reviewer_id == actor.pk else case_summary(row, show_subject=False)})


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def organization_platform_cases(request, organization_id):
    _, _, error = get_authenticated_organization_admin(request, organization_id)
    if error is not None:
        return error
    rows, page = admin_page(Case.objects.filter(
        organization_id=organization_id, events__kind=Event.ORGANIZATION_REQUESTED,
    ).distinct().order_by("-pk"), request)
    return Response({"cases": [organization_case_details(row) for row in rows], **page})


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def organization_case_response(request, organization_id, case_id):
    actor, membership, error = get_authenticated_organization_admin(request, organization_id)
    if error is not None:
        return error
    payload = OrganizationResponse(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    if not OrganizationMembership.objects.select_for_update(of=("self",)).filter(
        pk=membership.pk, is_active=True, user__is_active=True, user__role="ORGANIZATION_ADMIN",
        organization__verification_status="APPROVED",
    ).exists():
        return Response({"error": "Organization unavailable."}, status=403)
    row = Case.objects.select_for_update(of=("self",)).filter(
        pk=case_id, organization_id=organization_id, events__kind=Event.ORGANIZATION_REQUESTED,
    ).first()
    if row is None:
        return Response({"error": "Case unavailable."}, status=404)
    values = payload.validated_data
    if row.version != values["version"] or row.status != Status.AWAITING_ORGANIZATION:
        return Response({"error": "The case is no longer awaiting a response."}, status=409)
    row.status, row.version = Status.INVESTIGATING, row.version + 1
    row.save(update_fields=["status", "version", "updated_at"])
    record_case_event(row, actor, Event.ORGANIZATION_RESPONDED, values["message"])
    return Response({"case": organization_case_details(row)})
