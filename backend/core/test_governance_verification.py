from types import SimpleNamespace
from hashlib import sha256
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from .governance_verification_models import CredentialReview, OrganizationApplicationFollowup, VerificationDecision, VerificationEvidence
from .models import AuditLog, DoctorProfile, OrganizationApplication, PlatformGrant, User
from .platform_models import PlatformPermission


class VerificationGovernanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reviewer = User.objects.create_user(
            username="verification-reviewer", email="reviewer@example.test", role=User.Role.SUPER_ADMIN,
            is_staff=True, supabase_uid=uuid4(),
        )
        cls.other_admin = User.objects.create_user(
            username="audit-reviewer", email="audit@example.test", role=User.Role.SUPER_ADMIN,
            is_staff=True, supabase_uid=uuid4(),
        )
        cls.doctor = User.objects.create_user(
            username="synthetic-doctor-review", email="doctor@example.test", role=User.Role.DOCTOR,
            supabase_uid=uuid4(),
        )
        cls.profile = DoctorProfile.objects.create(
            user=cls.doctor, qualification="Synthetic qualification", specialization="General",
            license_number="SYNTHETIC-001", experience_years=3,
        )
        PlatformGrant.objects.create(user=cls.reviewer, permission=PlatformPermission.VERIFICATION)
        PlatformGrant.objects.create(user=cls.other_admin, permission=PlatformPermission.AUDIT)

    def setUp(self):
        self.client = APIClient()

        def user_for(token):
            user = next((row for row in (self.reviewer, self.other_admin, self.doctor) if str(row.supabase_uid) == token), None)
            if user is None:
                return None
            return SimpleNamespace(id=user.supabase_uid, email=user.email, user_metadata={})

        auth = patch("core.views.get_supabase_user", side_effect=user_for)
        auth.start()
        self.addCleanup(auth.stop)

    def call(self, method, path, actor, body=None):
        return getattr(self.client, method)(
            f"/api/{path}", body or {}, format="json", HTTP_AUTHORIZATION=f"Bearer {actor.supabase_uid}",
        )

    def test_verification_permission_does_not_include_audit_permission(self):
        response = self.call("get", "superadmin/verifications/?kind=PROFESSIONAL", self.other_admin)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.call("get", "superadmin/verifications/?kind=PROFESSIONAL", self.reviewer).status_code, 200)

    def test_decisions_require_current_version_and_audit_each_decision(self):
        review = CredentialReview.objects.create(
            professional=self.doctor, snapshot={"qualification": "Synthetic qualification"},
        )
        path = f"superadmin/verifications/professionals/{review.pk}/decision/"
        body = {"version": 1, "decision": "APPROVED", "reason": "Synthetic credentials reviewed"}
        accepted = self.call("post", path, self.reviewer, body)
        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_verified)
        self.assertEqual(AuditLog.objects.filter(target_model="CredentialReview", target_id=str(review.pk)).count(), 1)
        self.assertEqual(self.call("post", path, self.reviewer, body).status_code, 409)

        withdrawal = {"version": 2, "decision": "WITHDRAWN", "reason": "Synthetic registration could not be renewed"}
        response = self.call("post", path, self.reviewer, withdrawal)
        self.assertEqual(response.status_code, 200, response.data)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_verified)
        self.assertEqual(AuditLog.objects.filter(target_model="CredentialReview", target_id=str(review.pk)).count(), 2)
        self.assertEqual(review.decision_history.count(), 2)
        decision = review.decision_history.first()
        with self.assertRaises(PermissionDenied):
            decision.delete()
        with self.assertRaises(PermissionDenied):
            VerificationDecision.objects.filter(pk=decision.pk).update(reason="rewritten")

    def test_professional_can_submit_complete_credentials_without_self_verification(self):
        response = self.call("post", "professional/verification/", self.doctor)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status"], CredentialReview.Status.PENDING)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_verified)

    def test_organization_queue_does_not_return_evidence_urls(self):
        OrganizationApplication.objects.create(
            organization_name="Synthetic Clinic", organization_type="CLINIC", registration_number="SYN-VERIFY-ORG",
            organization_email="clinic@example.test", organization_phone="000000", address_line="Synthetic Street",
            city="Pune", state="MH", postal_code="000000", admin_full_name="Synthetic Owner",
            admin_email="owner@example.test", admin_phone="000000",
            verification_document_url="https://private.invalid/credential-file",
        )
        response = self.call("get", "superadmin/verifications/?kind=ORGANIZATION", self.reviewer)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("verification_document_url", response.data["applications"][0])

    def make_application(self):
        return OrganizationApplication.objects.create(
            organization_name="Synthetic Clinic", organization_type="CLINIC", registration_number="SYN-VERIFY-CLARIFY",
            organization_email="clinic@example.test", organization_phone="000000", address_line="Synthetic Street",
            city="Pune", state="MH", postal_code="000000", admin_full_name="Synthetic Owner",
            admin_email="owner@example.test", admin_phone="000000",
        )

    def test_evidence_is_scanned_saved_with_digest_and_downloaded_only_by_subject_or_reviewer(self):
        review = CredentialReview.objects.create(professional=self.doctor, snapshot={"registration": "SYNTHETIC-001"})
        review.reviewer = self.reviewer
        review.save(update_fields=["reviewer"])
        contents = b"%PDF-1.7\nsynthetic evidence\n%%EOF\n"
        upload = SimpleUploadedFile("credential.pdf", contents, content_type="application/pdf")
        with patch("core.governance_verification.scanner_socket_path", return_value="/synthetic/clamd.sock"), patch(
            "core.governance_verification.scan_with_clamd", return_value=True,
        ):
            response = self.client.post(
                f"/api/superadmin/verifications/evidence/professional/{review.pk}/",
                {"file": upload}, format="multipart", HTTP_AUTHORIZATION=f"Bearer {self.doctor.supabase_uid}",
            )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("storage_path", response.data)
        evidence = VerificationEvidence.objects.get(pk=response.data["id"])
        self.assertEqual(bytes(evidence.content_bytes), contents)
        self.assertEqual(evidence.sha256_digest, sha256(contents).hexdigest())

        denied = self.call("get", f"superadmin/verifications/evidence/{evidence.pk}/", self.other_admin)
        self.assertEqual(denied.status_code, 404)
        reviewer_response = self.call("get", f"superadmin/verifications/evidence/{evidence.pk}/", self.reviewer)
        self.assertEqual(reviewer_response.status_code, 200)
        self.assertEqual(b"".join(reviewer_response.streaming_content), contents)
        self.assertIn("private", reviewer_response["Cache-Control"])
        self.assertIn("no-store", reviewer_response["Cache-Control"])
        self.assertNotIn("db-evidence", reviewer_response["Content-Disposition"])

    def test_evidence_upload_fails_closed_when_scanner_is_unavailable(self):
        review = CredentialReview.objects.create(professional=self.doctor, snapshot={"registration": "SYNTHETIC-001"})
        upload = SimpleUploadedFile("credential.pdf", b"%PDF-1.7\nsynthetic evidence", content_type="application/pdf")
        with patch("core.governance_verification.scanner_socket_path", side_effect=Exception("synthetic outage")):
            response = self.client.post(
                f"/api/superadmin/verifications/evidence/professional/{review.pk}/",
                {"file": upload}, format="multipart", HTTP_AUTHORIZATION=f"Bearer {self.doctor.supabase_uid}",
            )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(VerificationEvidence.objects.exists())

    def test_organization_clarification_is_expiring_single_use_and_blocks_decision_until_answered(self):
        application = self.make_application()
        requested = self.call(
            "post", f"superadmin/verifications/organizations/{application.pk}/clarification/", self.reviewer,
            {"message": "Please attach the synthetic registration record."},
        )
        self.assertEqual(requested.status_code, 200, requested.data)
        email = mail.outbox[-1]
        self.assertEqual(email.to, [application.admin_email])
        token = email.body.split("One-time response token: ", 1)[1].splitlines()[0]
        self.assertNotIn(token, email.body.split("Submit a response at: ", 1)[1].splitlines()[0])
        decision_path = f"superadmin/organizations/{application.pk}/review/"
        blocked = self.call("post", decision_path, self.reviewer, {"action": "REJECT", "rejection_reason": "Synthetic"})
        self.assertEqual(blocked.status_code, 409)

        response = self.client.post(
            f"/api/organization/applications/{application.pk}/clarification/",
            {"token": token, "message": "Synthetic registration record attached."}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        repeated = self.client.post(
            f"/api/organization/applications/{application.pk}/clarification/",
            {"token": token, "message": "Replay must fail."}, format="json",
        )
        self.assertEqual(repeated.status_code, 404)
        self.assertEqual(self.call("post", decision_path, self.reviewer, {
            "action": "REJECT", "rejection_reason": "Synthetic record was not accepted.",
        }).status_code, 200)
        followup = OrganizationApplicationFollowup.objects.get(application=application)
        self.assertEqual(followup.clarification_response, "Synthetic registration record attached.")
        self.assertEqual(VerificationDecision.objects.filter(application=application).count(), 1)
