from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from rest_framework.test import APIClient

from datetime import time, timedelta

from django.utils import timezone

from .governance_cases_models import GovernanceCase
from .models import Appointment, DoctorProfile, Organization, PatientComplaint, PlatformGrant, User
from .platform_models import PlatformPermission


class AssignedGovernanceCaseAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reviewer = User.objects.create_user(
            username="case-reviewer-one", email="case-one@example.test", role=User.Role.SUPER_ADMIN,
            is_staff=True, supabase_uid=uuid4(),
        )
        cls.other = User.objects.create_user(
            username="case-reviewer-two", email="case-two@example.test", role=User.Role.SUPER_ADMIN,
            is_staff=True, supabase_uid=uuid4(),
        )
        cls.outsider = User.objects.create_user(
            username="case-outsider", email="case-outside@example.test", role=User.Role.SUPER_ADMIN,
            is_staff=True, supabase_uid=uuid4(),
        )
        for user in (cls.reviewer, cls.other):
            PlatformGrant.objects.create(user=user, permission=PlatformPermission.CASES)
        PlatformGrant.objects.create(user=cls.outsider, permission=PlatformPermission.AUDIT)

    def setUp(self):
        self.client = APIClient()

        def user_for(token):
            user = next((row for row in (self.reviewer, self.other, self.outsider) if str(row.supabase_uid) == token), None)
            return SimpleNamespace(id=user.supabase_uid, email=user.email, user_metadata={}) if user else None

        auth = patch("core.views.get_supabase_user", side_effect=user_for)
        auth.start()
        self.addCleanup(auth.stop)

    def request(self, method, path, actor, body=None):
        return getattr(self.client, method)(
            f"/api/{path}", body or {}, format="json", HTTP_AUTHORIZATION=f"Bearer {actor.supabase_uid}",
        )

    def make_case(self, reviewer=None):
        return GovernanceCase.objects.create(
            opened_by=self.reviewer, reviewer=reviewer, category=GovernanceCase.Category.SECURITY,
            subject="Synthetic incident", description="Synthetic case access fixture.",
        )

    def test_case_details_are_limited_to_assignee_and_unassigned_case_can_be_claimed(self):
        row = self.make_case()
        path = f"superadmin/cases/{row.pk}/"
        self.assertEqual(self.request("get", path, self.reviewer).status_code, 404)

        claimed = self.request("patch", path, self.reviewer, {
            "version": 1, "action": "ASSIGN", "reviewer_id": self.reviewer.pk,
        })
        self.assertEqual(claimed.status_code, 200, claimed.data)
        self.assertEqual(self.request("get", path, self.reviewer).status_code, 200)

    def test_assigned_case_details_and_subject_are_hidden_from_other_case_reviewer(self):
        row = self.make_case(self.reviewer)
        path = f"superadmin/cases/{row.pk}/"
        self.assertEqual(self.request("get", path, self.other).status_code, 404)
        listed = self.request("get", "superadmin/cases/", self.other)
        self.assertEqual(listed.status_code, 200, listed.data)
        self.assertEqual(listed.data["cases"][0]["subject"], "")
        self.assertEqual(self.request("get", path, self.reviewer).status_code, 200)

    def test_complaint_queue_requires_cases_scope_and_returns_no_clinical_description(self):
        patient = User.objects.create_user(username="case-patient", email="patient@example.test", role=User.Role.PATIENT)
        doctor = User.objects.create_user(username="case-doctor", email="doctor@example.test", role=User.Role.DOCTOR)
        profile = DoctorProfile.objects.create(
            user=doctor, qualification="Synthetic MD", specialization="General", license_number="CASE-SYNTHETIC-01",
            experience_years=2,
        )
        organization = Organization.objects.create(
            name="Synthetic Case Clinic", organization_type=Organization.OrganizationType.CLINIC,
            registration_number="CASE-SYNTHETIC-ORG", email="clinic@example.test", phone_number="000000",
            address_line="Synthetic Street", city="Pune", state="MH", postal_code="000000",
            verification_status=Organization.VerificationStatus.APPROVED, created_by=self.reviewer,
        )
        appointment = Appointment.objects.create(
            patient=patient, doctor=profile, organization=organization,
            appointment_date=timezone.localdate() - timedelta(days=1), start_time=time(9), end_time=time(9, 30),
            visit_type=Appointment.VisitType.HOSPITAL, patient_name="Synthetic Patient", patient_age=30,
            patient_gender="Other", patient_phone="0000000000", reason_for_visit="Synthetic",
            status=Appointment.Status.COMPLETED,
        )
        complaint = PatientComplaint.objects.create(
            appointment=appointment, subject="Synthetic complaint", description="Sensitive synthetic details.",
        )
        denied = self.request("get", "superadmin/complaints/", self.outsider)
        self.assertEqual(denied.status_code, 403)
        allowed = self.request("get", "superadmin/complaints/", self.reviewer)
        self.assertEqual(allowed.status_code, 200, allowed.data)
        self.assertEqual(allowed.data["complaints"][0]["id"], complaint.pk)
        self.assertEqual(set(allowed.data["complaints"][0]), {"id", "status", "created_at", "appointment__organization_id"})
        self.assertNotIn("description", allowed.data["complaints"][0])
