from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from rest_framework.test import APIClient

from .home_catalogue_models import HomeCareEligibility, HomeCareService
from .home_catalogue_services import coverage_for_address, eligible_home_care_memberships, service_is_open
from .models import AuditLog, DoctorProfile, NurseProfile, Organization, OrganizationMembership, User


class HomeCareCatalogueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def account(name, role):
            return User.objects.create_user(
                username=name, email=f"{name}@example.test", role=role, supabase_uid=uuid4(),
            )

        cls.admin = account("home-catalogue-admin", User.Role.ORGANIZATION_ADMIN)
        cls.nurse = account("home-catalogue-nurse", User.Role.NURSE)
        cls.doctor = account("home-catalogue-doctor", User.Role.DOCTOR)
        cls.receptionist = account("home-catalogue-receptionist", User.Role.RECEPTIONIST)
        cls.organization, cls.outside = [
            Organization.objects.create(
                name=name, organization_type="CLINIC", registration_number=name,
                email=f"{slug}@example.test", created_by=cls.admin, verification_status="APPROVED", scheduling_timezone="Asia/Kolkata",
            )
            for name, slug in (("Synthetic Home Clinic", "home-clinic"), ("Another Clinic", "another-clinic"))
        ]
        for actor in (cls.admin, cls.nurse, cls.doctor, cls.receptionist):
            OrganizationMembership.objects.create(organization=cls.organization, user=actor, role=actor.role)
        NurseProfile.objects.create(user=cls.nurse, qualification="Synthetic verified qualification", license_number="hc-001", is_verified=True)
        DoctorProfile.objects.create(
            user=cls.doctor, qualification="Synthetic doctor qualification", specialization="Synthetic",
            license_number="hc-002", is_verified=True,
        )

    def endpoint(self, suffix, organization=None):
        return f"/api/organizations/{(organization or self.organization).pk}/home-care/{suffix}/"

    def request(self, method, suffix, data=None, *, actor=None, organization=None):
        actor = actor or self.admin
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION="Bearer fixture")
        identity = SimpleNamespace(id=str(actor.supabase_uid), email=actor.email, user_metadata={})
        with patch("core.views.get_supabase_user", return_value=identity):
            return getattr(api, method)(self.endpoint(suffix, organization), data, format="json")

    def service_data(self, **override):
        return {
            "name": "Home nursing check", "description": "Synthetic service for verified testing.",
            "professional_role": "NURSE", "qualification_requirements": "Verified suitable qualification",
            "duration_minutes": 30, "operating_hours": {"0": [{"start": "09:00", "end": "12:00"}]},
            "service_fee": "0.10", "professional_fee": "200.10", "additional_fee": "0.20",
            "additional_fee_description": "Supplies", "currency": "INR", "is_active": True,
            **override,
        }

    def add_service(self, **override):
        response = self.request("post", "services", self.service_data(**override))
        self.assertEqual(response.status_code, 201, response.data)
        return HomeCareService.objects.get(pk=response.data["service"]["id"])

    def add_coverage(self, **override):
        response = self.request("post", "coverage", {
            "locality": "  Sample    locality  ", "postal_code": "40 0001", "travel_buffer_minutes": 35,
            "travel_fee": "19.90", "is_active": True, **override,
        })
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["coverage"]

    def set_eligibility(self, service, staff, *, active=True, confirmed=True):
        return self.request("patch", "eligibility", {
            "service_id": service.pk, "staff_id": staff.pk, "is_active": active, "qualifications_confirmed": confirmed,
        })

    def test_public_discovery_requires_approved_active_service_and_coverage(self):
        service = self.add_service()
        public = APIClient()
        path = "/api/public/home-care/"
        self.assertEqual(public.get(path).data["services"], [])
        coverage = self.add_coverage()
        self.add_service(name="Inactive service", is_active=False)
        self.assertEqual(coverage["locality"], "Sample locality")
        self.assertEqual(coverage["postal_code"], "400001")
        self.assertEqual(
            coverage_for_address(self.organization.pk, "SAMPLE   LOCALITY", "400 001").pk, coverage["id"],
        )
        self.assertIsNone(coverage_for_address(self.outside.pk, "Sample locality", "400001"))
        self.assertEqual(public.get(path, {"locality": "Elsewhere"}).data["services"], [])
        data = public.get(path, {"service": "nursing", "postal_code": "40 0001"}).data["services"]
        self.assertEqual([row["id"] for row in data], [service.pk])
        self.assertEqual(data[0]["coverage"][0]["estimate"], {
            "currency": "INR", "service_fee": "0.10", "professional_fee": "200.10", "travel_fee": "19.90",
            "additional_fee": "0.20", "total": "220.30",
        })
        self.assertNotIn("staff", data[0])
        self.assertNotIn("address_line", data[0]["organization"])
        self.organization.verification_status = "SUSPENDED"
        self.organization.save(update_fields=["verification_status"])
        self.assertEqual(public.get(path).data["services"], [])
        self.assertIsNone(coverage_for_address(self.organization.pk, "Sample locality", "400001"))

    def test_configuration_is_scoped_and_audited(self):
        self.assertEqual(self.request("get", "catalogue", actor=self.receptionist).status_code, 403)
        self.assertEqual(self.request("post", "services", self.service_data(), actor=self.doctor).status_code, 403)
        self.assertEqual(self.request("get", "catalogue", organization=self.outside).status_code, 403)
        service = self.add_service()
        self.add_coverage()
        self.assertEqual(self.request("post", "services", self.service_data(name="Another fee", currency="USD")).status_code, 409)
        invalid_hours = {"0": [{"start": "09:00", "end": "12:00"}, {"start": "11:30", "end": "12:30"}]}
        self.assertEqual(self.request("patch", f"services/{service.pk}", {"operating_hours": invalid_hours}).status_code, 400)
        self.assertEqual(self.request("post", "services", self.service_data(service_fee="-1.00")).status_code, 400)
        self.assertEqual(self.request("post", "services", self.service_data(name=service.name.upper())).status_code, 409)
        self.assertEqual(self.request("patch", f"services/{service.pk}", {"currency": "EUR"}).status_code, 409)
        catalogue = self.request("get", "catalogue")
        self.assertEqual(catalogue.status_code, 200)
        self.assertEqual({member["id"] for member in catalogue.data["staff"]}, {self.nurse.pk, self.doctor.pk})
        audits = AuditLog.objects.filter(action=AuditLog.Action.HOME_CARE_CONFIGURATION, organization=self.organization)
        self.assertEqual(set(audits.values_list("target_model", flat=True)), {"HomeCareService", "HomeCareCoverage"})

    def test_eligibility_checks_role_qualification_attestation_and_current_verification(self):
        service = self.add_service()
        self.assertEqual(self.set_eligibility(service, self.nurse, confirmed=False).status_code, 400)
        self.assertEqual(self.set_eligibility(service, self.doctor).status_code, 409)
        self.assertEqual(self.set_eligibility(service, self.receptionist).status_code, 409)
        approval = self.set_eligibility(service, self.nurse)
        self.assertEqual(approval.status_code, 200, approval.data)
        self.assertTrue(approval.data["eligibility"]["eligible"])
        current = eligible_home_care_memberships(service)
        self.assertEqual(list(current.values_list("user_id", flat=True)), [self.nurse.pk])
        NurseProfile.objects.filter(user=self.nurse).update(is_verified=False)
        self.assertFalse(current.exists())
        NurseProfile.objects.filter(user=self.nurse).update(is_verified=True, qualification="Updated credential")
        self.assertFalse(current.exists())
        self.assertTrue(self.set_eligibility(service, self.nurse).data["eligibility"]["eligible"])
        self.assertEqual(self.request("patch", f"services/{service.pk}", {"qualification_requirements": "New requirements"}).status_code, 200)
        self.assertFalse(current.exists())
        self.assertTrue(self.set_eligibility(service, self.nurse).data["eligibility"]["eligible"])
        OrganizationMembership.objects.filter(organization=self.organization, user=self.nurse).update(is_active=False)
        self.assertFalse(current.exists())
        self.assertEqual(self.set_eligibility(service, self.nurse, active=False, confirmed=False).status_code, 200)
        self.assertFalse(HomeCareEligibility.objects.get(service=service).is_active)

    def test_operating_hours_cover_entire_organization_local_interval(self):
        service = self.add_service()
        local_open = datetime(2026, 12, 28, 3, 30, tzinfo=UTC)
        self.assertTrue(service_is_open(service, local_open, local_open + timedelta(minutes=30)))
        self.assertFalse(service_is_open(service, local_open - timedelta(minutes=1), local_open + timedelta(minutes=29)))
        self.assertFalse(service_is_open(service, local_open, local_open + timedelta(minutes=181)))
        self.assertFalse(service_is_open(service, local_open + timedelta(days=1), local_open + timedelta(days=1, minutes=30)))
