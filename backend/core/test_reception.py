from datetime import datetime, time, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from rest_framework.test import APIClient

from .models import Appointment, AuditLog, DoctorAvailability, DoctorProfile, Organization, OrganizationMembership, User


class ReceptionPermissionsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def account(handle, role, **details):
            return User.objects.create_user(
                username=handle, email=f"{handle}@example.test", supabase_uid=uuid4(), role=role, **details,
            )

        cls.actor = account("reception-synthetic", User.Role.RECEPTIONIST)
        cls.patient = account("reception-patient", User.Role.PATIENT, phone_number="+91 9876543210")
        doctor_user = account("reception-doctor", User.Role.DOCTOR)
        cls.doctor = DoctorProfile.objects.create(
            user=doctor_user, specialization="Synthetic", qualification="Synthetic", license_number="RECEPTION-TEST", is_verified=True,
        )
        cls.orgs = [Organization.objects.create(
            name=f"Synthetic organization {index}", organization_type="CLINIC", registration_number=f"reception-{index}",
            email=f"organization-{index}@example.test", verification_status="APPROVED", created_by=doctor_user,
        ) for index in (1, 2)]
        cls.membership = OrganizationMembership.objects.create(
            user=cls.actor, organization=cls.orgs[0], role=User.Role.RECEPTIONIST,
        )
        for organization in cls.orgs:
            OrganizationMembership.objects.create(user=doctor_user, organization=organization, role=User.Role.DOCTOR)
        cls.now = datetime(2026, 12, 21, 9, tzinfo=timezone.utc)
        cls.appointments = [Appointment.objects.create(
            patient=cls.patient, doctor=cls.doctor, organization=organization, appointment_date=cls.now.date(),
            start_time=time(10 + index), end_time=time(10 + index, 30), status=Appointment.Status.CONFIRMED,
            patient_name="Synthetic patient", patient_age=40, patient_gender="Other",
            patient_phone=cls.patient.phone_number, reason_for_visit="Synthetic confidential reason",
            existing_conditions="Synthetic confidential condition",
        ) for index, organization in enumerate(cls.orgs)]

    def setUp(self):
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f"Bearer {self.actor.supabase_uid}")
        identity = SimpleNamespace(id=str(self.actor.supabase_uid), email=self.actor.email, user_metadata={})
        auth = patch("core.views.get_supabase_user", return_value=identity)
        clock = patch("django.utils.timezone.now", return_value=self.now)
        auth.start()
        clock.start()
        self.addCleanup(auth.stop)
        self.addCleanup(clock.stop)

    def test_operational_list_enforces_facility_and_minimum_fields(self):
        own, outside = self.orgs
        payload = self.api.get(f"/api/reception/{own.pk}/appointments/").data
        self.assertEqual([record["id"] for record in payload["appointments"]], [self.appointments[0].pk])
        row = payload["appointments"][0]
        self.assertEqual(row["patient_name"], "Synthetic patient")
        self.assertFalse({"reason_for_visit", "existing_conditions", "patient_phone", "patient_age", "patient_id"} & row.keys())
        direct = self.api.get(f"/api/reception/{own.pk}/appointments/?appointment={self.appointments[0].pk}")
        self.assertEqual([record["id"] for record in direct.data["appointments"]], [self.appointments[0].pk])
        foreign_direct = self.api.get(f"/api/reception/{own.pk}/appointments/?appointment={self.appointments[1].pk}")
        self.assertEqual(foreign_direct.data["appointments"], [])
        self.assertEqual(self.api.get(f"/api/reception/{outside.pk}/appointments/").status_code, 403)
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active"])
        self.assertEqual(self.api.get(f"/api/reception/{own.pk}/appointments/").status_code, 403)

    def test_only_nonclinical_queue_actions_and_no_cross_facility_access(self):
        appointment, outside = self.appointments
        organization = self.orgs[0]
        path = f"/api/appointments/{appointment.pk}/queue/"
        def transition(action, version):
            return self.api.patch(path, {"organization_id": organization.pk, "expected_version": version, "action": action}, format="json")

        self.assertEqual(transition("CHECK_IN", 0).data["queue"]["state"], "CHECKED_IN")
        self.assertEqual(transition("WAITING", 1).data["queue"]["state"], "WAITING")
        for action in ("VITALS_READY", "IN_CONSULTATION", "NO_SHOW"):
            self.assertEqual(transition(action, 2).status_code, 403)
        self.assertEqual(self.api.get(f"/api/appointments/{outside.pk}/queue/?organization_id={organization.pk}").status_code, 404)

    def test_clinical_professional_and_management_endpoints_are_prohibited(self):
        appointment = self.appointments[0]
        org = self.orgs[0].pk
        for path in (
            f"/api/encounters/{appointment.pk}/workspace/?organization_id={org}",
            f"/api/encounters/{appointment.pk}/medication-orders/?organization_id={org}",
            f"/api/doctor/patients/{self.patient.pk}/health-vault/?organization_id={org}",
            f"/api/doctor/patients/{self.patient.pk}/records/?organization_id={org}",
            f"/api/vitals/?organization_id={org}&appointment_id={appointment.pk}",
            f"/api/organization/{org}/staff-invitations/",
            f"/api/organization/{org}/staff-memberships/",
            f"/api/organization/{org}/operational-analytics/",
            "/api/patient/emergency-profile/",
            "/api/patient/prescriptions/",
        ):
            with self.subTest(path=path):
                self.assertIn(self.api.get(path).status_code, (403, 404))
        for path, method in (
            (f"/api/encounters/{appointment.pk}/complete/", "post"),
            ("/api/vitals/", "post"),
            ("/api/doctor/prescriptions/", "post"),
            (f"/api/organization/{org}/announcements/", "post"),
        ):
            with self.subTest(path=path):
                self.assertIn(getattr(self.api, method)(path, {}, format="json").status_code, (403, 404))
        leave_decision = self.api.patch(
            f"/api/organizations/{org}/staff-leave/999/", {"status": "APPROVED"}, format="json",
        )
        self.assertEqual(leave_decision.status_code, 403)

    def test_booking_and_reschedule_use_canonical_slots_and_audit(self):
        organization = self.orgs[0]
        day = self.now.date() + timedelta(days=1)
        DoctorAvailability.objects.create(
            doctor=self.doctor, organization=organization, weekday=day.weekday(),
            start_time=time(9), end_time=time(11), slot_duration_minutes=30,
        )
        path = f"/api/reception/{organization.pk}/appointments/"
        payload = {
            "doctor_id": self.doctor.pk, "appointment_date": day.isoformat(), "start_time": "09:00",
            "patient_name": "Synthetic patient", "patient_age": 40, "patient_gender": "Other",
            "patient_email": self.patient.email, "patient_phone": self.patient.phone_number,
            "existing_conditions": "This clinical data must not be accepted",
        }
        self.assertEqual(self.api.post(path, {**payload, "patient_phone": "0000000000"}, format="json").status_code, 404)
        booked = self.api.post(path, payload, format="json")
        self.assertEqual(booked.status_code, 201, booked.data)
        appointment = Appointment.objects.get(pk=booked.data["appointment"]["id"])
        self.assertEqual(appointment.patient_id, self.patient.pk)
        self.assertEqual(appointment.existing_conditions, "")
        self.assertIsNotNone(appointment.scheduled_start)
        self.assertEqual(self.api.post(path, payload, format="json").status_code, 409)
        next_path = f"/api/appointments/{appointment.pk}/reschedule/"
        update = {"new_date": day.isoformat(), "new_time": "09:30"}
        self.assertEqual(self.api.post(next_path, {**update, "organization_id": self.orgs[1].pk}, format="json").status_code, 403)
        result = self.api.post(next_path, {**update, "organization_id": organization.pk}, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["appointment"]["start_time"], "09:30")
        self.assertEqual(AuditLog.objects.filter(actor=self.actor, target_id=str(appointment.pk)).count(), 2)
