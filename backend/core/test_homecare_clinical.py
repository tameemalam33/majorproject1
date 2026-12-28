from datetime import timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from .home_catalogue_models import HomeCareEligibility
from .models import Appointment, CareTask, ConsultationNote, MedicationAdministration, MedicationOrder, Prescription
from .queue_models import InAppNotification
from .test_homecare_workflow import HomeCareFixtures


class HomeCareClinicalTests(HomeCareFixtures, TestCase):
    def api_client(self, actor):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {actor.supabase_uid}")
        return client

    def start_visit(self, visit, performer):
        proposal = self.approved_proposal(visit, performer)
        self.assertEqual(self.act(performer, visit, "ACCEPT", proposal_id=proposal).status_code, 200)
        confirmed = self.act(self.patient, visit, "CONFIRM", proposal_id=proposal)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.now = self.starts
        self.assertEqual(self.act(performer, visit, "ARRIVE").status_code, 200)
        response = self.act(performer, visit, "START", identity_code=confirmed.data["visit"]["identity_code"])
        self.assertEqual(response.status_code, 200, response.data)
        visit.refresh_from_db()
        return visit.clinical_appointment

    def test_nursing_order_outcome_and_escalation_are_limited_to_participants(self):
        self.service.requires_medication_order = True
        self.service.save(update_fields=["requires_medication_order"])
        prescription = Prescription.objects.create(
            patient=self.patient, doctor=self.doctor_profile, organization=self.org, diagnosis="Synthetic",
            medicines=[{"name": "Synthetic order", "dosage": "Synthetic dose", "frequency": "Synthetic timing"}],
        )
        order = MedicationOrder.objects.create(
            prescription=prescription, medicine_index=0, medicine_name="Synthetic order", dose="Synthetic dose",
            route="Synthetic route", scheduled_at=self.starts,
        )
        submitted = self.submit()
        self.assertEqual(submitted.status_code, 201)
        visit = self.patient.home_care_visits.get(pk=submitted.data["visit"]["id"])
        self.assertEqual(self.act(self.doctor, visit, "CLAIM").status_code, 200)
        approved = self.act(
            self.doctor, visit, "APPROVE", assessment_notes="Synthetic review", clinical_instructions="Synthetic authorized work",
            medication_order_id=order.pk,
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        appointment = self.start_visit(visit, self.nurse)
        workspace = f"/api/encounters/{appointment.pk}/workspace/"
        self.assertEqual(self.api_client(self.doctor).get(workspace).status_code, 403)
        self.assertEqual(self.api_client(self.nurse).get(workspace).status_code, 200)
        self.assertEqual(self.request(self.doctor, "get", f"{visit.pk}/clinical/").status_code, 200)
        self.assertEqual(self.request(self.reception, "get", f"{visit.pk}/clinical/").status_code, 403)
        self.assertEqual(self.request(self.patient, "get", f"{visit.pk}/clinical/").status_code, 403)
        self.assertEqual(self.request(self.nurse, "post", f"{visit.pk}/administration/", status="HELD", dose="Changed").status_code, 400)
        self.assertEqual(self.request(self.doctor, "post", f"{visit.pk}/administration/", status="HELD").status_code, 403)
        outcome = self.request(self.nurse, "post", f"{visit.pk}/administration/", status="HELD", observations="Synthetic note")
        self.assertEqual(outcome.status_code, 201, outcome.data)
        self.assertEqual(self.request(self.nurse, "post", f"{visit.pk}/administration/", status="HELD").status_code, 409)
        self.assertEqual(MedicationAdministration.objects.get(order=order).recorded_by_id, self.nurse.pk)
        escalated = self.request(self.nurse, "post", f"{visit.pk}/escalations/", reason="Synthetic escalation", observations="Synthetic observation")
        self.assertEqual(escalated.status_code, 201, escalated.data)
        target = f"{visit.pk}/escalations/{escalated.data['escalation']['id']}/"
        self.assertEqual(self.request(self.nurse, "patch", target, response_type="INSTRUCTIONS", response="Synthetic").status_code, 403)
        response = self.request(self.doctor, "patch", target, response_type="FACILITY_REFERRAL", response="Synthetic reply")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(InAppNotification.objects.filter(subject_id=visit.pk, kind="HOME_CARE_ESCALATION").count(), 2)
        CareTask.objects.filter(appointment=appointment).update(status=CareTask.Status.COMPLETED, notes="Synthetic complete")
        self.assertEqual(self.act(self.nurse, visit, "COMPLETE").status_code, 200)
        owner = self.request(self.patient, "get", f"{visit.pk}/clinical/")
        self.assertEqual(owner.status_code, 200)
        self.assertEqual(owner.data["medication"]["administration"]["status"], "HELD")
        self.assertEqual(owner.data["escalations"], [])
        HomeCareEligibility.objects.filter(service=self.service, membership=self.memberships[self.nurse.pk]).update(is_active=False)
        self.assertEqual(self.api_client(self.nurse).get(workspace).status_code, 403)
        self.assertEqual(self.request(self.nurse, "get", f"{visit.pk}/clinical/").status_code, 403)

    def test_completed_managed_visit_feedback_and_complaint_are_private(self):
        visit = self.approved_visit()
        appointment = self.start_visit(visit, self.nurse)
        patient, other = self.api_client(self.patient), self.api_client(self.other)
        feedback = {"appointment_id": appointment.pk, "service_rating": 5, "waiting_rating": 4,
                    "professionalism_rating": 5, "comments": "Synthetic private feedback"}
        self.assertEqual(patient.post("/api/patient/feedback/", feedback, format="json").status_code, 404)
        CareTask.objects.filter(appointment=appointment).update(status=CareTask.Status.COMPLETED, notes="Synthetic complete")
        self.assertEqual(self.act(self.nurse, visit, "COMPLETE").status_code, 200)
        self.assertEqual(other.post("/api/patient/feedback/", feedback, format="json").status_code, 404)
        result = patient.post("/api/patient/feedback/", feedback, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertTrue(result.data["feedback"]["home_care_managed"])
        self.assertEqual(patient.post("/api/patient/feedback/", feedback, format="json").status_code, 409)

        complaints = "/api/patient/complaints/"
        complaint = {"appointment_id": appointment.pk, "subject": "Synthetic private topic",
                     "description": "Synthetic private complaint"}
        self.assertEqual(other.post(complaints, complaint, format="json").status_code, 404)
        result = patient.post(complaints, complaint, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(patient.post(complaints, complaint, format="json").status_code, 200)
        self.assertEqual(other.get(complaints).data["complaints"], [])
        complaint_id = result.data["complaint"]["id"]
        route = f"/api/organization/{self.org.pk}/complaints/{complaint_id}/"
        update = {"status": "IN_REVIEW", "message": "Synthetic organization response"}
        self.assertEqual(self.api_client(self.reception).patch(route, update, format="json").status_code, 403)
        self.assertEqual(self.api_client(self.admin).patch(route, update, format="json").status_code, 200)
        self.assertEqual(patient.get(complaints).data["complaints"][0]["updates"][0]["message"], update["message"])

    def test_signed_doctor_draft_and_home_care_state_finalize_together(self):
        self.service.professional_role = "DOCTOR"
        self.service.save(update_fields=["professional_role"])
        self.approve_provider(self.doctor)
        visit = self.approved_visit()
        appointment = self.start_visit(visit, self.doctor)
        requester = self.api_client(self.doctor)
        draft = requester.put(f"/api/encounters/{appointment.pk}/draft/", {
            "version": 0, "symptoms": "Synthetic symptoms", "diagnosis": "Synthetic diagnosis",
            "treatment_plan": "Synthetic plan", "clinical_observations": "",
        }, format="json")
        self.assertEqual(draft.status_code, 200, draft.data)
        version = draft.data["draft"]["version"]
        regular = requester.post(f"/api/encounters/{appointment.pk}/complete/", {"version": version}, format="json")
        self.assertEqual(regular.status_code, 409)
        self.assertEqual(self.act(self.doctor, visit, "COMPLETE", draft_version=version + 1).status_code, 409)
        self.now += timedelta(minutes=2)
        final = self.act(self.doctor, visit, "COMPLETE", draft_version=version)
        self.assertEqual(final.status_code, 200, final.data)
        self.assertEqual(final.data["clinical_result"]["note"]["diagnosis"], "Synthetic diagnosis")
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.COMPLETED)
        self.assertEqual(ConsultationNote.objects.filter(appointment=appointment).count(), 1)
