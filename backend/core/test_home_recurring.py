from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .home_catalogue_models import HomeCareCoverage, HomeCareEligibility, HomeCareService
from .home_recurring_models import HomeCareOccurrence, HomeCarePlan
from .home_recurring_services import generate_due_occurrences
from .homecare_models import HomeCareVisit
from .models import DoctorProfile, InAppNotification, Organization, OrganizationMembership, StaffShift, User
from .platform_models import PlatformGrant, PlatformPermission


class HomeCarePlanFixtures:
    def setUp(self):
        super().setUp()
        self.admin = self.user("admin", "ORGANIZATION_ADMIN")
        self.doctor = self.user("doctor", "DOCTOR")
        self.patient = self.user("patient", "PATIENT")
        self.stranger = self.user("stranger", "PATIENT")
        self.superadmin = self.user("superadmin", "SUPER_ADMIN", is_staff=True, is_superuser=True)
        # The role alone is intentionally insufficient for platform analytics.
        PlatformGrant.objects.create(user=self.superadmin, permission=PlatformPermission.ANALYTICS)
        self.organization = Organization.objects.create(
            name="Home Service Example", organization_type="CLINIC", registration_number="home-recurring",
            email="clinic@example.test", verification_status="APPROVED", created_by=self.admin,
            scheduling_timezone="UTC",
        )
        OrganizationMembership.objects.create(user=self.admin, organization=self.organization, role="ORGANIZATION_ADMIN")
        membership = OrganizationMembership.objects.create(user=self.doctor, organization=self.organization, role="DOCTOR")
        DoctorProfile.objects.create(
            user=self.doctor, specialization="Test clinician", qualification="Test qualification",
            license_number="home-recurring-demo", is_verified=True,
        )
        self.service = HomeCareService.objects.create(
            organization=self.organization, name="Monitoring", professional_role="DOCTOR", duration_minutes=30,
            operating_hours={str(day): [{"start": "08:00", "end": "18:00"}] for day in range(7)},
            is_active=True, recurring_eligible=True, service_fee=Decimal("90"), professional_fee=Decimal("40"),
        )
        self.coverage = HomeCareCoverage.objects.create(
            organization=self.organization, locality="Synthetic locality", postal_code="101010",
            travel_buffer_minutes=15, travel_fee=Decimal("10"), is_active=True,
        )
        HomeCareEligibility.objects.create(service=self.service, membership=membership, qualification_snapshot="Test qualification")
        self.now = timezone.now()
        self.day = self.now.astimezone(UTC).date() + timedelta(days=2)
        self.start = datetime.combine(self.day, time(10), tzinfo=UTC)
        StaffShift.objects.create(
            organization=self.organization, staff=self.doctor, assigned_by=self.admin, kind=StaffShift.Kind.CUSTOM,
            starts_at=self.start - timedelta(hours=2), ends_at=self.start + timedelta(hours=4), timezone="UTC",
        )
        self.source = HomeCareVisit.objects.create(
            patient=self.patient, organization=self.organization, service=self.service, coverage=self.coverage,
            assessor=self.doctor, patient_name="Synthetic patient", patient_age=50, patient_gender="Other",
            contact_phone="1234567890", address="Private Example Street", locality=self.coverage.locality,
            postal_code=self.coverage.postal_code, reason="Private synthetic request", approved_at=self.now,
            clinical_instructions="Private synthetic assessment", recurring_requested=True, preferred_start=self.now,
            authorization_until=self.day, state=HomeCareVisit.State.COMPLETED,
        )
        self.auth = patch("core.views.get_supabase_user", side_effect=self.provider_identity)
        self.auth.start()
        self.addCleanup(self.auth.stop)

    @staticmethod
    def user(label, role, **values):
        return User.objects.create_user(
            username=label, email=label + "@example.test", role=role, supabase_uid=uuid4(), **values,
        )

    def provider_identity(self, token):
        row = User.objects.filter(pk=int(token)).first()
        if row:
            return SimpleNamespace(id=str(row.supabase_uid), email=row.email, email_confirmed_at=timezone.now())
        return None

    def request(self, method, url, actor, data=None):
        return getattr(APIClient(), method)(
            "/api" + url, data=data or {}, format="json", HTTP_AUTHORIZATION=f"Bearer {actor.pk}",
        )

    def create(self, actor=None, **details):
        return self.request("post", "/home-care/plans/", actor or self.doctor, {
            "source_visit_id": self.source.pk, "start_date": self.day, "end_date": self.day,
            "weekdays": [self.day.isoweekday()], "visit_times": ["10:00"], **details,
        })

    def change(self, plan, action, version, actor=None):
        return self.request("patch", f"/home-care/plans/{plan}/", actor or self.patient, {"action": action, "version": version})


class HomeCarePlanTests(HomeCarePlanFixtures, TestCase):
    def test_assessment_consent_worker_idempotency_and_notification_isolation(self):
        self.assertEqual(self.create(self.admin).status_code, 403)
        self.assertEqual(self.create(self.patient).status_code, 403)
        self.assertEqual(self.create(end_date=self.day + timedelta(days=1)).status_code, 403)
        self.assertEqual(self.create(visit_times=["06:00"]).status_code, 400)
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        plan_id = response.data["plan"]["id"]
        self.assertEqual(response.data["plan"]["estimate"]["total"], "140.00")
        self.assertEqual(self.change(plan_id, "CONFIRM", 1, self.stranger).status_code, 404)
        self.assertEqual(self.change(plan_id, "CONFIRM", 1, self.doctor).status_code, 403)
        self.assertEqual(generate_due_occurrences(limit=20, now=self.now), (0, 0))
        response = self.change(plan_id, "CONFIRM", 1)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.change(plan_id, "PAUSE", 1).status_code, 409)
        call_command("process_home_care_recurrences")
        call_command("process_home_care_recurrences")
        item = HomeCareOccurrence.objects.select_related("visit").get(plan_id=plan_id)
        self.assertEqual(item.status, HomeCareOccurrence.Status.GENERATED)
        self.assertEqual(item.visit.state, HomeCareVisit.State.AWAITING_ASSIGNMENT)
        self.assertIsNone(item.visit.current_assignment_id)
        self.assertEqual(HomeCareVisit.objects.count(), 2)
        notices = InAppNotification.objects.filter(kind="HOME_CARE_UPDATE", subject_id=item.visit_id)
        self.assertEqual(list(notices.values_list("recipient_id", flat=True)), [self.patient.pk])
        self.assertEqual(self.request("get", f"/home-care/plans/{plan_id}/", self.stranger).status_code, 404)

    def test_pause_pricing_change_and_missed_recovery(self):
        result = self.create()
        self.assertEqual(result.status_code, 201, result.data)
        plan_id = result.data["plan"]["id"]
        self.assertEqual(self.change(plan_id, "CONFIRM", 1).status_code, 200)
        self.assertEqual(self.change(plan_id, "PAUSE", 2).status_code, 200)
        self.assertEqual(generate_due_occurrences(limit=20, now=self.now), (0, 0))
        self.assertEqual(self.change(plan_id, "RESUME", 3).status_code, 200)
        HomeCareService.objects.filter(pk=self.service.pk).update(service_fee=Decimal("91"))
        self.assertEqual(generate_due_occurrences(limit=20, now=timezone.now()), (1, 0))
        occurrence = HomeCareOccurrence.objects.get(plan_id=plan_id)
        self.assertEqual(occurrence.block_reason, "ESTIMATE_CHANGED")
        self.assertEqual(generate_due_occurrences(limit=20, now=self.start), (1, 0))
        occurrence.refresh_from_db()
        self.assertEqual(occurrence.status, HomeCareOccurrence.Status.MISSED)
        self.assertEqual(HomeCareVisit.objects.count(), 1)

    def test_medication_occurrence_requires_a_new_review_and_order(self):
        HomeCareService.objects.filter(pk=self.service.pk).update(requires_medication_order=True)
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        plan_id = response.data["plan"]["id"]
        self.assertEqual(self.change(plan_id, "CONFIRM", 1).status_code, 200)
        self.assertEqual(generate_due_occurrences(limit=20, now=timezone.now()), (1, 1))
        visit = HomeCareOccurrence.objects.get(plan_id=plan_id).visit
        self.assertEqual(visit.state, HomeCareVisit.State.REQUESTED)
        self.assertIsNone(visit.medication_order_id)
        self.assertIsNone(visit.assessor_id)
        self.assertFalse(visit.clinical_instructions)

    def test_analytics_aggregates_and_scrubs_clinical_information(self):
        path = f"/organization/{self.organization.pk}/home-care/analytics/"
        self.assertEqual(self.request("get", path, self.patient).status_code, 403)
        response = self.request("get", path, self.admin)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["request_count"], 1)
        self.assertEqual(response.data["service_demand"][0]["count"], 1)
        self.assertNotContains(response, self.source.address)
        self.assertNotContains(response, self.source.reason)
        result = self.request("get", "/superadmin/home-care/analytics/", self.superadmin)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["organizations_by_status"]["APPROVED"], 1)
        self.assertNotIn("staff_workload", result.data)
        self.assertNotContains(result, self.source.address)


class HomeCarePlanConcurrencyTests(HomeCarePlanFixtures, TransactionTestCase):
    def test_concurrent_generation_uses_distinct_postgres_sessions_and_creates_one_visit(self):
        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL scheduling locks are required.")
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        plan_id = response.data["plan"]["id"]
        self.assertEqual(self.change(plan_id, "CONFIRM", 1).status_code, 200)
        barrier = Barrier(2, timeout=10)

        def cycle():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '15s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid, = cursor.fetchone()
                barrier.wait()
                _, rendered = generate_due_occurrences(limit=20, now=timezone.now())
                return pid, rendered
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, second = list(executor.map(lambda _index: cycle(), range(2)))
        self.assertNotEqual(first[0], second[0])
        self.assertEqual(sorted((first[1], second[1])), [0, 1])
        self.assertEqual(HomeCarePlan.objects.get(pk=plan_id).occurrences.count(), 1)
        self.assertEqual(HomeCareVisit.objects.count(), 2)
