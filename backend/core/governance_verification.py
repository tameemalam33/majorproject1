"""Least-privilege verification queue for organization and professional reviews."""
from hashlib import sha256
from io import BytesIO
from secrets import token_urlsafe
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .governance_verification_models import (
    CredentialReview, OrganizationApplicationFollowup, VerificationDecision, VerificationEvidence,
)
from .models import AuditLog, DoctorProfile, NurseProfile, OrganizationApplication, User
from .platform_access import PlatformPermission, require_platform
from .vault_scan import ScanError, scan_with_clamd, scanner_socket_path
from .vault_services import MAX_UPLOAD_SIZE
from .views import admin_page, get_active_local_user, record_admin_decision


EVIDENCE_SIZE_LIMIT = min(MAX_UPLOAD_SIZE, 5 * 1024 * 1024)
EVIDENCE_TYPES = {
    "application/pdf": ("pdf", b"%PDF-"),
    "image/jpeg": ("jpg", b"\xff\xd8\xff"),
    "image/png": ("png", b"\x89PNG\r\n\x1a\n"),
}


def evidence_history(rows):
    return [{
        "id": item.pk, "decision": item.decision, "reason": item.reason, "version": item.version,
        "reviewer": item.reviewer.get_full_name() or item.reviewer.username,
        "created_at": item.created_at,
    } for item in rows.select_related("reviewer").order_by("created_at", "pk")]


def evidence_file_type(upload):
    data = upload.read(EVIDENCE_SIZE_LIMIT + 1)
    if not data or len(data) > EVIDENCE_SIZE_LIMIT:
        return None, None, None
    declared = (getattr(upload, "content_type", "") or "").split(";", 1)[0].strip().lower()
    for content_type, (extension, signature) in EVIDENCE_TYPES.items():
        if data.startswith(signature) and declared == content_type:
            return content_type, extension, data
    return None, None, None


def applicant_matches(user, application):
    email = (user.email or "").strip().casefold()
    return bool(email and email in {
        (application.admin_email or "").strip().casefold(),
        (application.organization_email or "").strip().casefold(),
    })


def evidence_upload_subject(request, kind, subject_id):
    actor, error = get_active_local_user(request)
    if error is not None:
        return actor, None, None, error
    if kind == "organization":
        application = OrganizationApplication.objects.filter(pk=subject_id).first()
        if application is None or application.status != OrganizationApplication.Status.PENDING:
            return actor, None, None, Response({"error": "Organization application unavailable."}, status=404)
        if actor.role == User.Role.SUPER_ADMIN:
            _, reviewer_error = require_platform(request, PlatformPermission.VERIFICATION)
            if reviewer_error is None:
                return actor, application, None, None
        if applicant_matches(actor, application):
            return actor, application, None, None
        return actor, None, None, Response({"error": "Organization application unavailable."}, status=404)
    if kind == "professional":
        review = CredentialReview.objects.filter(pk=subject_id).first()
        if review is None:
            return actor, None, None, Response({"error": "Credential review unavailable."}, status=404)
        if actor.pk == review.professional_id:
            return actor, None, review, None
        if actor.role == User.Role.SUPER_ADMIN:
            _, reviewer_error = require_platform(request, PlatformPermission.VERIFICATION)
            if reviewer_error is None:
                return actor, None, review, None
        return actor, None, None, Response({"error": "Credential review unavailable."}, status=404)
    return actor, None, None, Response({"error": "Verification subject unavailable."}, status=404)


def credential_snapshot(user):
    profile = getattr(user, "doctor_profile", None) if user.role == User.Role.DOCTOR else getattr(user, "nurse_profile", None)
    if profile is None:
        return None
    return {
        "name": user.get_full_name() or user.username,
        "role": user.role,
        "qualification": profile.qualification,
        "registration": profile.license_number,
        "specialization": getattr(profile, "specialization", ""),
        "experience_years": profile.experience_years,
    }


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
@transaction.atomic
def submit_professional_verification(request):
    user, error = get_active_local_user(request)
    if error is not None:
        return error
    snapshot = credential_snapshot(user)
    if snapshot is None:
        return Response({"error": "A doctor or nurse profile is required."}, status=403)
    if request.method == "GET":
        row = CredentialReview.objects.filter(professional=user).first()
        if row is None:
            return Response({"review": None})
        return Response({"review": {
            "id": row.pk, "status": row.status, "version": row.version, "submitted_at": row.submitted_at,
            "reviewed_at": row.reviewed_at, "reason": row.reason,
            "evidence": [{"id": evidence.pk, "content_type": evidence.content_type,
                          "size_bytes": evidence.size_bytes, "created_at": evidence.created_at}
                         for evidence in row.verification_evidence.order_by("created_at", "pk")],
            "decision_history": evidence_history(row.decision_history.all()),
        }})
    if not snapshot["qualification"].strip() or not snapshot["registration"].strip():
        return Response({"error": "Complete your qualification and professional registration before submitting."}, status=400)
    row = CredentialReview.objects.select_for_update().filter(professional=user).first()
    if row is None:
        row = CredentialReview.objects.create(professional=user, snapshot=snapshot, submitted_at=timezone.now())
    else:
        if row.status == CredentialReview.Status.PENDING:
            return Response({"error": "Your credentials are already awaiting review.", "version": row.version}, status=409)
        row.snapshot, row.status = snapshot, CredentialReview.Status.PENDING
        row.submitted_at, row.reviewed_at, row.reviewer, row.reason = timezone.now(), None, None, ""
        row.version += 1
        row.save(update_fields=["snapshot", "status", "submitted_at", "reviewed_at", "reviewer", "reason", "version"])
    return Response({"id": row.pk, "status": row.status, "version": row.version}, status=201)


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def verification_queue(request):
    actor, error = require_platform(request, PlatformPermission.VERIFICATION)
    if error is not None:
        return error
    kind = request.query_params.get("kind", "ORGANIZATION").upper()
    if kind == "ORGANIZATION":
        applications_query = OrganizationApplication.objects.select_related("reviewed_by").prefetch_related(
            "verification_evidence", "verification_decisions__reviewer",
        ).order_by("created_at", "pk")
        application_id = request.query_params.get("application_id")
        if application_id:
            applications_query = applications_query.filter(pk=application_id)
        status_filter = request.query_params.get("status", "").upper()
        if status_filter:
            if status_filter not in OrganizationApplication.Status.values:
                return Response({"error": "Choose a valid application status."}, status=400)
            applications_query = applications_query.filter(status=status_filter)
        search = request.query_params.get("search", "").strip()[:200]
        if search:
            applications_query = applications_query.filter(
                Q(organization_name__icontains=search) | Q(registration_number__icontains=search)
                | Q(organization_email__icontains=search) | Q(city__icontains=search)
            )
        rows, page = admin_page(applications_query, request)
        applications = []
        for row in rows:
            followup = getattr(row, "followup", None)
            applications.append({
                "id": row.pk, "name": row.organization_name, "registration": row.registration_number,
                "contact": row.organization_email, "status": row.status, "reason": row.rejection_reason,
                "reviewed_at": row.reviewed_at, "reviewer": row.reviewed_by.get_full_name() if row.reviewed_by else None,
                "clarification": ({
                    "request": followup.clarification_request, "response": followup.clarification_response,
                    "responded_at": followup.responded_at, "expires_at": followup.expires_at,
                } if followup else None),
                "decision_history": evidence_history(row.verification_decisions.all()),
                "evidence": [{"id": evidence.pk, "content_type": evidence.content_type,
                              "size_bytes": evidence.size_bytes, "created_at": evidence.created_at}
                             for evidence in row.verification_evidence.all()],
            })
        return Response({"kind": kind, "applications": applications, **page})
    if kind != "PROFESSIONAL":
        return Response({"error": "Select organization or professional verification."}, status=400)
    reviews_query = CredentialReview.objects.select_related("professional", "reviewer").prefetch_related(
        "verification_evidence", "decision_history__reviewer",
    ).order_by("submitted_at", "pk")
    review_id = request.query_params.get("review_id")
    if review_id:
        reviews_query = reviews_query.filter(pk=review_id)
    role_filter = request.query_params.get("role", "").upper()
    if role_filter in (User.Role.DOCTOR, User.Role.NURSE):
        reviews_query = reviews_query.filter(professional__role=role_filter)
    status_filter = request.query_params.get("status", "").upper()
    if status_filter:
        if status_filter not in CredentialReview.Status.values:
            return Response({"error": "Choose a valid professional review status."}, status=400)
        reviews_query = reviews_query.filter(status=status_filter)
    search = request.query_params.get("search", "").strip()[:200]
    if search:
        reviews_query = reviews_query.filter(
            Q(professional__first_name__icontains=search) | Q(professional__last_name__icontains=search)
            | Q(professional__username__icontains=search) | Q(professional__email__icontains=search)
            | Q(snapshot__qualification__icontains=search) | Q(snapshot__registration__icontains=search)
        )
    reviews, page = admin_page(reviews_query, request)
    return Response({"kind": kind, "professionals": [{
        "id": row.pk, "user_id": row.professional_id, "name": row.professional.get_full_name() or row.professional.username,
        "role": row.professional.role, "status": row.status, "version": row.version,
        "snapshot": row.snapshot, "reason": row.reason, "submitted_at": row.submitted_at,
        "reviewed_at": row.reviewed_at, "reviewer": row.reviewer.get_full_name() if row.reviewer else None,
        "evidence_count": row.verification_evidence.count(),
        "evidence": [{"id": evidence.pk, "content_type": evidence.content_type,
                      "size_bytes": evidence.size_bytes, "created_at": evidence.created_at}
                     for evidence in row.verification_evidence.all()],
        "decision_history": evidence_history(row.decision_history.all()),
    } for row in reviews], **page})


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def professional_decision(request, review_id):
    actor, error = require_platform(request, PlatformPermission.VERIFICATION, lock=True)
    if error is not None:
        return error
    row = CredentialReview.objects.select_for_update().select_related("professional").filter(pk=review_id).first()
    if row is None:
        return Response({"error": "Credential review not found."}, status=404)
    if request.data.get("version") != row.version:
        return Response({"error": "The credential review changed. Reload before deciding."}, status=409)
    decision = request.data.get("decision")
    if decision not in (CredentialReview.Status.APPROVED, CredentialReview.Status.REJECTED, CredentialReview.Status.WITHDRAWN):
        return Response({"error": "Select an available verification decision."}, status=400)
    reason = request.data.get("reason", "")
    if not isinstance(reason, str) or len(reason.strip()) > 2000 or decision != CredentialReview.Status.APPROVED and not reason.strip():
        return Response({"error": "A reason of at most 2,000 characters is required for this decision."}, status=400)
    user = User.objects.select_for_update().filter(pk=row.professional_id).first()
    profile_model = DoctorProfile if user.role == User.Role.DOCTOR else NurseProfile if user.role == User.Role.NURSE else None
    profile = profile_model.objects.select_for_update().filter(user=user).first() if profile_model else None
    if profile is None:
        return Response({"error": "The professional profile is unavailable."}, status=409)
    if decision == CredentialReview.Status.WITHDRAWN:
        profile.is_verified = False
        profile.save(update_fields=["is_verified"])
    elif decision == CredentialReview.Status.APPROVED:
        profile.is_verified = True
        profile.save(update_fields=["is_verified"])
    row.status, row.reason, row.reviewer = decision, reason.strip(), actor
    row.version += 1
    row.reviewed_at = timezone.now()
    row.save(update_fields=["status", "reason", "reviewer", "version", "reviewed_at"])
    VerificationDecision.objects.create(
        credential=row, reviewer=actor, kind=VerificationDecision.Kind.PROFESSIONAL,
        decision=decision, reason=row.reason, version=row.version,
        snapshot={"professional_id": row.professional_id, "credential": row.snapshot},
    )
    record_admin_decision(f"CREDENTIAL_{decision}", actor, "CredentialReview", row.pk)
    return Response({"id": row.pk, "status": row.status, "version": row.version, "reviewed_at": row.reviewed_at})


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def verification_evidence_upload(request, kind, subject_id):
    actor, application, credential, error = evidence_upload_subject(request, kind, subject_id)
    if error is not None:
        return error
    upload = request.FILES.get("file")
    if upload is None:
        return Response({"error": "Attach one PDF, JPEG or PNG verification file."}, status=400)
    content_type, extension, data = evidence_file_type(upload)
    if data is None:
        return Response({"error": "Verification evidence must be a valid PDF, JPEG or PNG under 5 MiB."}, status=400)
    try:
        clean = scan_with_clamd([data], scanner_socket_path())
    except ScanError as scan_error:
        if scan_error.code == "scanner_flagged":
            return Response({"error": "The evidence file did not pass the malware scan."}, status=422)
        return Response({"error": "Secure evidence upload is unavailable until malware scanning is healthy."}, status=503)
    except Exception:
        return Response({"error": "Secure evidence upload is unavailable until malware scanning is healthy."}, status=503)
    if not clean:
        return Response({"error": "The evidence file did not pass the malware scan."}, status=422)
    storage_path = "db-evidence/" + uuid4().hex
    digest = sha256(data).hexdigest()
    try:
        evidence = VerificationEvidence.objects.create(
            application=application, credential=credential, storage_path=storage_path,
            content_type=content_type, size_bytes=len(data), sha256_digest=digest, content_bytes=data,
        )
        AuditLog.objects.create(
            action=AuditLog.Action.DOCUMENT_UPLOAD, actor=actor, actor_role=actor.role,
            target_model="VerificationEvidence", target_id=str(evidence.pk),
        )
    except Exception:
        return Response({"error": "Evidence could not be stored securely."}, status=503)
    return Response({
        "id": evidence.pk, "content_type": evidence.content_type, "size_bytes": evidence.size_bytes,
        "created_at": evidence.created_at,
    }, status=201)


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def verification_evidence(request, evidence_id):
    evidence = VerificationEvidence.objects.select_related("credential__professional", "credential__reviewer", "application").filter(pk=evidence_id).first()
    if evidence is None:
        return Response({"error": "Verification evidence unavailable."}, status=404)
    actor, error = get_active_local_user(request)
    if error is not None:
        return error
    is_reviewer = False
    if actor.role == User.Role.SUPER_ADMIN:
        _, reviewer_error = require_platform(request, PlatformPermission.VERIFICATION)
        is_reviewer = reviewer_error is None
    is_subject = bool(
        evidence.credential_id and evidence.credential.professional_id == actor.pk
        or evidence.application_id and applicant_matches(actor, evidence.application)
    )
    if not is_reviewer and not is_subject:
        return Response({"error": "Verification evidence unavailable."}, status=404)
    if is_reviewer and evidence.credential_id and evidence.credential.reviewer_id not in (None, actor.pk):
        if not actor.platform_grants.filter(permission=PlatformPermission.OWNER).exists():
            return Response({"error": "This evidence is assigned to another reviewer."}, status=403)
    data = bytes(evidence.content_bytes or b"")
    if not data or not evidence.sha256_digest or len(data) != evidence.size_bytes or sha256(data).hexdigest() != evidence.sha256_digest:
        return Response({"error": "Verification evidence failed integrity checks."}, status=503)
    AuditLog.objects.create(
        action=AuditLog.Action.DOCUMENT_ACCESS_AUTHORIZED, actor=actor, actor_role=actor.role,
        target_model="VerificationEvidence", target_id=str(evidence.pk),
    )
    extension = next((ext for mime, (ext, _) in EVIDENCE_TYPES.items() if mime == evidence.content_type), None)
    if extension is None:
        return Response({"error": "Verification evidence is unavailable."}, status=503)
    response = FileResponse(BytesIO(data), as_attachment=True, filename=f"verification-evidence.{extension}", content_type=evidence.content_type)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def request_organization_clarification(request, application_id):
    actor, error = require_platform(request, PlatformPermission.VERIFICATION, lock=True)
    if error is not None:
        return error
    message = request.data.get("message")
    if not isinstance(message, str) or not message.strip() or len(message.strip()) > 2000:
        return Response({"error": "Enter a clarification request of at most 2,000 characters."}, status=400)
    application = OrganizationApplication.objects.select_for_update().filter(pk=application_id).first()
    if application is None or application.status != OrganizationApplication.Status.PENDING:
        return Response({"error": "Organization application unavailable."}, status=404)
    token = token_urlsafe(32)
    followup, _ = OrganizationApplicationFollowup.objects.get_or_create(
        application=application,
        defaults={"token_digest": sha256(token.encode()).hexdigest(), "expires_at": timezone.now() + timedelta(days=7)},
    )
    followup.token_digest = sha256(token.encode()).hexdigest()
    followup.expires_at = timezone.now() + timedelta(days=7)
    followup.clarification_request = message.strip()
    followup.clarification_response = ""
    followup.responded_at = None
    followup.save(update_fields=["token_digest", "expires_at", "clarification_request", "clarification_response", "responded_at"])
    reply_url = f"{settings.PUBLIC_APP_URL}/organizations/applications/{application.pk}/clarification"
    try:
        delivered = send_mail(
            "Mediqo organization verification clarification",
            f"A reviewer requested more information for {application.organization_name}.\n\n{message.strip()}\n\nSubmit a response at: {reply_url}\nOne-time response token: {token}\nThis token expires in seven days.",
            settings.DEFAULT_FROM_EMAIL, [application.admin_email], fail_silently=False,
        )
    except Exception:
        delivered = 0
    if delivered != 1:
        # Returning a 503 commits an atomic view unless it is explicitly rolled
        # back. Never leave a request marked active when no token was delivered.
        transaction.set_rollback(True)
        return Response({"error": "The clarification request could not be delivered."}, status=503)
    AuditLog.objects.create(
        action=AuditLog.Action.PLATFORM_CASE_CHANGE, actor=actor, actor_role=actor.role,
        target_model="OrganizationApplication", target_id=str(application.pk),
    )
    return Response({"status": "requested", "expires_at": followup.expires_at})


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def respond_organization_clarification(request, application_id):
    token = request.data.get("token")
    message = request.data.get("message")
    if not isinstance(token, str) or not token or not isinstance(message, str) or not message.strip() or len(message.strip()) > 2000:
        return Response({"error": "Provide the clarification token and a response of at most 2,000 characters."}, status=400)
    followup = OrganizationApplicationFollowup.objects.select_for_update().select_related("application").filter(
        application_id=application_id,
    ).first()
    if followup is None or followup.expires_at <= timezone.now() or followup.responded_at is not None:
        return Response({"error": "Clarification link unavailable or expired."}, status=404)
    supplied_digest = sha256(token.encode()).hexdigest()
    if not constant_time_compare(supplied_digest, followup.token_digest):
        return Response({"error": "Clarification link unavailable or expired."}, status=404)
    if followup.application.status != OrganizationApplication.Status.PENDING:
        return Response({"error": "Organization application unavailable."}, status=409)
    followup.clarification_response = message.strip()
    followup.responded_at = timezone.now()
    followup.save(update_fields=["clarification_response", "responded_at"])
    AuditLog.objects.create(
        action=AuditLog.Action.PLATFORM_CASE_CHANGE, actor=None, actor_role="EXTERNAL_APPLICANT",
        target_model="OrganizationApplication", target_id=str(application_id),
    )
    return Response({"status": "received", "received_at": followup.responded_at})
