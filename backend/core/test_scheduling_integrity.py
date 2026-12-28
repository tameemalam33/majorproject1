from datetime import UTC, datetime, timedelta

from django.test import TestCase

from .models import Appointment, DoctorProfile, Organization, User
from .roster_models import StaffShift
from .scheduling_integrity import scheduling_preflight


class SchedulingPreflightTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="preflight-owner", email="preflight-owner@example.test")
        self.patient = User.objects.create_user(username="preflight-patient", email="preflight-patient@example.test")
        self.doctor_user = User.objects.create_user(
            username="preflight-doctor", email="preflight-doctor@example.test", role=User.Role.DOCTOR,
        )
        self.doctor = DoctorProfile.objects.create(
            user=self.doctor_user, specialization="Synthetic", qualification="Synthetic", license_number="preflight",
        )
        self.first = self.organization("preflight-one")
        self.second = self.organization("preflight-two")
        self.start = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=5)

    def organization(self, name):
        return Organization.objects.create(
            name=name, organization_type=Organization.OrganizationType.CLINIC, registration_number=name,
            email=f"{name}@example.test", verification_status=Organization.VerificationStatus.APPROVED,
            created_by=self.owner,
        )

    def appointment(self, organization, patient, *, legacy=False, status=Appointment.Status.CONFIRMED):
        start = self.start
        return Appointment.objects.create(
            doctor=self.doctor, patient=patient, organization=organization,
            appointment_date=start.date(), start_time=start.time(), end_time=(start + timedelta(minutes=30)).time(),
            scheduled_start=None if legacy else start,
            scheduled_end=None if legacy else start + timedelta(minutes=30), schedule_timezone="UTC",
            status=status, patient_name="Synthetic", patient_age=30, patient_gender="Other",
            patient_phone="0000000000", reason_for_visit="Synthetic test reservation",
        )

    def test_preflight_reports_overlaps_without_record_identifiers(self):
        self.appointment(self.first, self.patient, legacy=True)
        second_patient = User.objects.create_user(username="preflight-patient-two", email="preflight-patient-two@example.test")
        self.appointment(self.second, second_patient)
        result = scheduling_preflight("default")
        self.assertEqual(result["legacy_reservations"], 1)
        self.assertEqual(result["all_active_overlaps"]["doctor_pairs"], 1)
        self.assertEqual(result["canonical_active_overlaps"]["doctor_pairs"], 0)
        self.assertTrue(all(isinstance(value, int) for value in result["all_active_overlaps"].values()))
        self.assertNotIn("patient_id", str(result))

    def test_on_duty_same_facility_shift_allows_an_appointment(self):
        self.appointment(self.first, self.patient)
        StaffShift.objects.create(
            organization=self.first, staff=self.doctor_user, assigned_by=self.owner,
            starts_at=self.start - timedelta(hours=1), ends_at=self.start + timedelta(hours=3),
            timezone="UTC", kind=StaffShift.Kind.CUSTOM,
        )
        result = scheduling_preflight("default")
        self.assertEqual(result["staff_conflicts"], {})
        self.assertEqual(result["patient_conflicts"], {})

    def test_cancelled_appointment_does_not_enter_active_conflicts(self):
        self.appointment(self.first, self.patient, status=Appointment.Status.CANCELLED)
        result = scheduling_preflight("default")
        self.assertEqual(result["active_reservations"], 0)
        self.assertEqual(result["all_active_overlaps"], {"doctor_pairs": 0, "patient_pairs": 0})
