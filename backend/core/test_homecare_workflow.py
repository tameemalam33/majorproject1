from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from threading import Barrier
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from .home_catalogue_models import HomeCareCoverage, HomeCareEligibility, HomeCareService
from .homecare_models import HomeCareAssignment, HomeCareVisit
from .homecare_services import expire_homecare_reservations
from .models import Appointment, CareTask, DoctorAvailability, DoctorProfile, NurseProfile, Organization, OrganizationMembership, User
from .queue_models import InAppNotification
from .roster_models import StaffLeave, StaffShift


class HomeCareFixtures:
    def setUp(self):
        super().setUp()
        self.now = datetime(2040, 1, 4, 8, tzinfo=UTC)
        self.starts = self.now + timedelta(days=1, hours=2)
        self.identities = {}
        self.patient = self.account("patient", "PATIENT")
        self.other = self.account("other", "PATIENT")
        self.admin = self.account("admin", "ORGANIZATION_ADMIN")
        self.reception = self.account("reception", "RECEPTIONIST")
        self.doctor = self.account("doctor", "DOCTOR")
        self.nurse = self.account("nurse", "NURSE")
        self.org = self.organization("home", self.admin)
        self.outside = self.organization("outside", self.admin)
        self.foreign_reception = self.account("foreign-reception", "RECEPTIONIST")
        OrganizationMembership.objects.create(organization=self.outside, user=self.foreign_reception, role="RECEPTIONIST")
        self.memberships = {
            account.pk: OrganizationMembership.objects.create(organization=self.org, user=account, role=account.role)
            for account in (self.admin, self.reception, self.doctor, self.nurse)
        }
        self.doctor_profile = DoctorProfile.objects.create(
            user=self.doctor, specialization="Synthetic", qualification="Synthetic", license_number="HOME-TEST-DOC", is_verified=True,
        )
        NurseProfile.objects.create(user=self.nurse, qualification="Synthetic", license_number="HOME-TEST-NURSE", is_verified=True)
        self.service = HomeCareService.objects.create(
            organization=self.org, name="Care visit", description="Synthetic service", professional_role="NURSE", is_active=True,
            duration_minutes=30, operating_hours={str(day): [{"start": "08:00", "end": "18:00"}] for day in range(7)},
            service_fee=Decimal("100"), professional_fee=Decimal("50"),
        )
        self.coverage = HomeCareCoverage.objects.create(
            organization=self.org, locality="East", postal_code="100001", is_active=True,
            travel_buffer_minutes=15, travel_fee=Decimal("25"),
        )
        self.approve_provider(self.nurse)
        auth = patch("core.views.get_supabase_user", side_effect=self.identities.get)
        clock = patch("django.utils.timezone.now", side_effect=lambda: self.now)
        auth.start()
        clock.start()
        self.addCleanup(auth.stop)
        self.addCleanup(clock.stop)

    def account(self, key, role):
        user = User.objects.create_user(username=key, email=f"{key}@example.test", supabase_uid=uuid4(), role=role)
        self.identities[str(user.supabase_uid)] = SimpleNamespace(id=str(user.supabase_uid), email=user.email, user_metadata={})
        return user

    @staticmethod
    def organization(key, admin):
        return Organization.objects.create(
            name=key, organization_type="CLINIC", registration_number=key,
            email=f"{key}@example.test", verification_status="APPROVED", created_by=admin,
        )

    def approve_provider(self, user):
        HomeCareEligibility.objects.create(
            service=self.service, membership=self.memberships[user.pk], qualification_snapshot="Synthetic",
        )
        StaffShift.objects.create(
            organization=self.org, staff=user, assigned_by=self.admin, starts_at=self.starts - timedelta(hours=1),
            ends_at=self.starts + timedelta(hours=3), timezone="UTC", kind=StaffShift.Kind.CUSTOM,
        )

    def request(self, user, method, path, **body):
        request = getattr(APIClient(), method)
        options = {"HTTP_AUTHORIZATION": f"Bearer {user.supabase_uid}"}
        if method != "get":
            options.update(data=body, format="json")
        return request("/api/home-care/visits/" + path, **options)

    def submit(self, patient=None, **overrides):
        return self.request(patient or self.patient, "post", "", **{
            "service_id": self.service.pk, "patient_name": "Synthetic patient", "patient_age": 40, "patient_gender": "Other",
            "contact_phone": "+919876543210", "address": "Synthetic private address", "locality": "East",
            "postal_code": "100001", "reason": "Synthetic private intake", "preferred_start": self.starts.isoformat(),
            "emergency_confirmed": True, **overrides,
        })

    def act(self, actor, visit, action, *, version=None, **fields):
        visit.refresh_from_db()
        return self.request(actor, "patch", f"{visit.pk}/", action=action, version=version or visit.version, **fields)

    def approved_visit(self, patient=None):
        submitted = self.submit(patient)
        self.assertEqual(submitted.status_code, 201, submitted.data)
        visit = HomeCareVisit.objects.get(pk=submitted.data["visit"]["id"])
        claimed = self.act(self.doctor, visit, "CLAIM")
        self.assertEqual(claimed.status_code, 200, claimed.data)
        approved = self.act(self.doctor, visit, "APPROVE", assessment_notes="Synthetic care review", clinical_instructions="Synthetic instructions")
        self.assertEqual(approved.status_code, 200, approved.data)
        return visit

    def propose(self, visit, provider=None, **fields):
        return self.act(self.reception, visit, "PROPOSE", professional_id=(provider or self.nurse).pk,
                        starts_at=fields.pop("starts_at", self.starts.isoformat()), **fields)

    def approved_proposal(self, visit, provider=None):
        proposed = self.propose(visit, provider)
        self.assertEqual(proposed.status_code, 200, proposed.data)
        return proposed.data["visit"]["assignment"]["id"]


class HomeCareWorkflowTests(HomeCareFixtures, TestCase):
    def test_request_privacy_and_clinical_permissions(self):
        self.assertEqual(self.submit(emergency_confirmed=False).status_code, 400)
        self.assertEqual(self.submit(postal_code="100002").status_code, 400)
        result = self.submit()
        self.assertEqual(result.status_code, 201, result.data)
        visit = HomeCareVisit.objects.get(pk=result.data["visit"]["id"])
        for actor in (self.other, self.foreign_reception, self.nurse):
            self.assertEqual(self.request(actor, "get", f"{visit.pk}/").status_code, 404)
        for actor in (self.admin, self.reception):
            coordinator = self.request(actor, "get", f"{visit.pk}/").data["visit"]
            self.assertFalse({"reason", "address", "contact_phone", "patient_id", "assessment_notes"} & coordinator.keys())
            self.assertEqual(self.act(actor, visit, "CLAIM").status_code, 409)
        intake = self.request(self.doctor, "get", f"{visit.pk}/").data["visit"]
        self.assertNotIn("reason", intake)
        self.assertEqual(self.act(self.doctor, visit, "CLAIM").status_code, 200)
        self.assertEqual(self.act(self.doctor, visit, "CLARIFY", message="Synthetic question").status_code, 200)
        self.assertEqual(self.act(self.patient, visit, "RESPOND", message="Synthetic reply").status_code, 200)
        owner = self.request(self.patient, "get", f"{visit.pk}/").data["visit"]
        self.assertEqual([item["message"] for item in owner["clarifications"]], ["Synthetic question", "Synthetic reply"])
        self.assertEqual(self.act(self.admin, visit, "APPROVE", assessment_notes="Synthetic", clinical_instructions="Synthetic").status_code, 409)

    def test_price_snapshot_replacement_identity_and_completion(self):
        visit = self.approved_visit()
        original = self.approved_proposal(visit)
        self.assertNotIn("address", self.request(self.nurse, "get", f"{visit.pk}/").data["visit"])
        self.assertEqual(self.act(self.nurse, visit, "ACCEPT", proposal_id=original).status_code, 200)
        self.service.service_fee = Decimal("300")
        self.service.save(update_fields=["service_fee"])
        booked = self.act(self.patient, visit, "CONFIRM", proposal_id=original)
        self.assertEqual(booked.status_code, 200, booked.data)
        self.assertEqual(booked.data["visit"]["assignment"]["estimate"]["total"], "175.00")
        replacement = self.approved_proposal(visit)
        self.assertNotEqual(original, replacement)
        self.assertEqual(HomeCareAssignment.objects.get(pk=original).status, HomeCareAssignment.Status.SUPERSEDED)
        self.assertEqual(self.act(self.nurse, visit, "ACCEPT", proposal_id=replacement).status_code, 200)
        self.assertEqual(self.act(self.patient, visit, "CONFIRM", proposal_id=original).status_code, 409)
        approved = self.act(self.patient, visit, "CONFIRM", proposal_id=replacement)
        self.assertEqual(approved.status_code, 200, approved.data)
        code = approved.data["visit"]["identity_code"]
        self.assertEqual(approved.data["visit"]["estimate"]["total"], "375.00")
        provider = self.request(self.nurse, "get", f"{visit.pk}/").data["visit"]
        self.assertEqual(provider["address"], "Synthetic private address")
        self.assertNotIn("identity_code", provider)
        self.now = self.starts
        self.assertEqual(self.act(self.nurse, visit, "ARRIVE").status_code, 200)
        wrong = "000000" if code != "000000" else "999999"
        self.assertEqual(self.act(self.nurse, visit, "START", identity_code=wrong).status_code, 400)
        visit.refresh_from_db()
        self.assertEqual(visit.identity_attempts, 1)
        started = self.act(self.nurse, visit, "START", identity_code=code)
        self.assertEqual(started.status_code, 200, started.data)
        self.assertEqual(self.act(self.nurse, visit, "COMPLETE").status_code, 409)
        visit.refresh_from_db()
        CareTask.objects.filter(appointment=visit.clinical_appointment).update(
            status=CareTask.Status.COMPLETED, notes="Synthetic recorded outcome",
        )
        closed = self.act(self.nurse, visit, "COMPLETE")
        self.assertEqual(closed.status_code, 200, closed.data)
        self.assertEqual(closed.data["visit"]["final_charges"]["total"], "375.00")
        self.assertEqual(self.act(self.nurse, visit, "COMPLETE").status_code, 409)
        self.assertTrue(Appointment.objects.get(pk=visit.clinical_appointment_id).home_care_managed)
        notices = InAppNotification.objects.filter(kind="HOME_CARE_UPDATE", subject_id=visit.pk)
        self.assertTrue(notices.filter(recipient=self.patient).exists())
        self.assertFalse(notices.filter(recipient__in=[self.foreign_reception, self.other]).exists())

    def test_hold_expiry_and_travel_buffer(self):
        first, other = self.approved_visit(), self.approved_visit(self.other)
        proposal = self.approved_proposal(first)
        next_time = self.starts + timedelta(minutes=40)
        conflict = self.propose(other, starts_at=next_time.isoformat())
        self.assertEqual(conflict.status_code, 409, conflict.data)
        self.now += timedelta(minutes=31)
        self.assertEqual(expire_homecare_reservations(), 1)
        self.assertEqual(expire_homecare_reservations(), 0)
        self.assertEqual(HomeCareAssignment.objects.get(pk=proposal).status, HomeCareAssignment.Status.EXPIRED)
        self.assertEqual(self.propose(other, starts_at=next_time.isoformat()).status_code, 200)

    def test_roster_leave_eligibility_and_medication_requirement(self):
        visit = self.approved_visit()
        leave = StaffLeave.objects.create(
            organization=self.org, staff=self.nurse, date=self.starts.date(), end_date=self.starts.date(),
            starts_at=self.starts - timedelta(hours=3), ends_at=self.starts + timedelta(hours=3),
            timezone="UTC", status=StaffLeave.Status.APPROVED,
        )
        self.assertEqual(self.propose(visit).status_code, 409)
        leave.delete()
        proposal = self.approved_proposal(visit)
        self.memberships[self.nurse.pk].is_active = False
        self.memberships[self.nurse.pk].save(update_fields=["is_active"])
        self.assertEqual(self.act(self.nurse, visit, "ACCEPT", proposal_id=proposal).status_code, 404)
        self.service.requires_medication_order = True
        self.service.save(update_fields=["requires_medication_order"])
        other = HomeCareVisit.objects.get(pk=self.submit(self.other).data["visit"]["id"])
        self.assertEqual(self.act(self.doctor, other, "CLAIM").status_code, 200)
        self.assertEqual(self.act(self.doctor, other, "APPROVE", assessment_notes="Synthetic", clinical_instructions="Synthetic").status_code, 400)

    def test_hospital_slots_see_home_care_reservation(self):
        self.service.professional_role = "DOCTOR"
        self.service.save(update_fields=["professional_role"])
        self.approve_provider(self.doctor)
        visit = self.approved_visit()
        self.approved_proposal(visit, self.doctor)
        DoctorAvailability.objects.create(organization=self.org, doctor=self.doctor_profile, weekday=self.starts.weekday(),
                                          start_time=time(9), end_time=time(12), slot_duration_minutes=15)
        from .scheduling import available_slots

        slots = {row.start: row.state for row in available_slots(self.doctor_profile, self.org, self.starts.date())}
        self.assertEqual(slots[time(9, 30)], "AVAILABLE")
        self.assertEqual(slots[time(9, 45)], "BOOKED")
        self.assertEqual(slots[time(10, 30)], "BOOKED")
        self.assertEqual(slots[time(10, 45)], "AVAILABLE")

    def test_revoked_eligibility_denies_visit_and_patient_can_cancel_after_suspension(self):
        visit = self.approved_visit()
        proposal = self.approved_proposal(visit)
        eligibility = HomeCareEligibility.objects.get(service=self.service, membership=self.memberships[self.nurse.pk])
        eligibility.is_active = False
        eligibility.save(update_fields=["is_active"])
        self.assertEqual(self.request(self.nurse, "get", f"{visit.pk}/").status_code, 404)
        self.assertEqual(self.act(self.nurse, visit, "ACCEPT", proposal_id=proposal).status_code, 404)
        self.org.verification_status = Organization.VerificationStatus.SUSPENDED
        self.org.save(update_fields=["verification_status"])
        self.assertEqual(self.request(self.reception, "get", f"{visit.pk}/").status_code, 404)
        cancelled = self.act(self.patient, visit, "CANCEL")
        self.assertEqual(cancelled.status_code, 200, cancelled.data)
        self.assertEqual(cancelled.data["visit"]["state"], HomeCareVisit.State.CANCELLED)
        self.assertEqual(HomeCareAssignment.objects.get(pk=proposal).status, HomeCareAssignment.Status.CANCELLED)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL participant locks")
class ConcurrentHomeCareWorkflowTests(HomeCareFixtures, TransactionTestCase):
    def run_concurrently(self, *submissions):
        together = Barrier(2, timeout=15)

        def submit(operation):
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '15s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid, = cursor.fetchone()
                together.wait()
                return pid, operation().status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, submissions))
        self.assertEqual(len({pid for pid, _ in results}), 2)
        return sorted(status for _, status in results)

    def test_concurrent_proposals_reserve_professional_once(self):
        first, second = self.approved_visit(), self.approved_visit(self.other)
        self.assertEqual(self.run_concurrently(lambda: self.propose(first), lambda: self.propose(second)), [200, 409])
        self.assertEqual(HomeCareAssignment.objects.count(), 1)

    def test_concurrent_hospital_booking_and_home_hold_cannot_both_commit(self):
        self.service.professional_role = "DOCTOR"
        self.service.save(update_fields=["professional_role"])
        self.approve_provider(self.doctor)
        visit = self.approved_visit()
        DoctorAvailability.objects.create(
            organization=self.org, doctor=self.doctor_profile, weekday=self.starts.weekday(),
            start_time=time(9), end_time=time(12), slot_duration_minutes=30,
        )

        def book():
            return APIClient().post(
                "/api/appointments/book/", {
                    "doctor_id": self.doctor_profile.pk, "organization_id": self.org.pk,
                    "appointment_date": self.starts.date().isoformat(), "start_time": "10:00",
                    "patient_name": "Synthetic", "patient_age": 40, "patient_gender": "Other",
                    "patient_phone": "9999999999", "reason_for_visit": "Synthetic", "visit_type": "HOSPITAL",
                }, format="json", HTTP_AUTHORIZATION=f"Bearer {self.other.supabase_uid}",
            )

        results = self.run_concurrently(lambda: self.propose(visit, self.doctor), book)
        self.assertIn(results, ([200, 409], [201, 409]))
        self.assertEqual(HomeCareAssignment.objects.count() + Appointment.objects.count(), 1)

    def test_concurrent_completion_projects_once(self):
        visit = self.approved_visit()
        proposal = self.approved_proposal(visit)
        self.assertEqual(self.act(self.nurse, visit, "ACCEPT", proposal_id=proposal).status_code, 200)
        confirmed = self.act(self.patient, visit, "CONFIRM", proposal_id=proposal)
        self.assertEqual(confirmed.status_code, 200)
        self.now = self.starts
        self.assertEqual(self.act(self.nurse, visit, "ARRIVE").status_code, 200)
        self.assertEqual(self.act(self.nurse, visit, "START", identity_code=confirmed.data["visit"]["identity_code"]).status_code, 200)
        visit.refresh_from_db()
        CareTask.objects.filter(appointment=visit.clinical_appointment).update(
            status=CareTask.Status.COMPLETED, notes="Synthetic recorded outcome",
        )
        path = f"{visit.pk}/"
        version = visit.version

        def complete():
            return self.request(self.nurse, "patch", path, action="COMPLETE", version=version)

        self.assertEqual(self.run_concurrently(complete, complete), [200, 409])
        self.assertEqual(Appointment.objects.filter(home_care_managed=True, status=Appointment.Status.COMPLETED).count(), 1)
        self.assertEqual(InAppNotification.objects.filter(
            recipient=self.patient, kind="HOME_CARE_UPDATE", subject_id=visit.pk, event_key=f"v{version + 1}",
        ).count(), 1)
