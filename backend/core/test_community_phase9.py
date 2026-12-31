from django.test import TestCase
from django.utils import timezone
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .community_models import CommunityBookmark, CommunityComment, CommunityReaction, CommunityReport
from .models import Appointment, HealthcareStory, NurseProfile, OrganizationMembership, User
from .test_phase_51b import Phase51BFixtures


class CommunityWorkflowTests(Phase51BFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.story = HealthcareStory.objects.create(
            organization=self.org, author=self.admin, title="Synthetic care guide",
            description="Synthetic educational content", category=HealthcareStory.Category.HEALTH_AWARENESS,
            status=HealthcareStory.Status.PUBLISHED, moderated_by=self.superadmin, published_at=timezone.now(),
        )

    def test_feed_uses_persisted_engagement_sort_and_pagination(self):
        popular = HealthcareStory.objects.create(
            organization=self.org, author=self.admin, title="Popular synthetic guide", description="Content",
            status=HealthcareStory.Status.PUBLISHED, moderated_by=self.superadmin, published_at=timezone.now(),
        )
        CommunityReaction.objects.create(story=popular, user=self.patient)
        response = self.request("get", "/api/community/feed/?sort=popular&page_size=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["id"], popular.pk)
        self.assertEqual(response.data["results"][0]["likes"], 1)
        self.assertTrue(response.data["has_next"])

    def test_authenticated_feed_query_count_does_not_grow_per_story(self):
        stories = [self.story]
        stories.extend(HealthcareStory.objects.create(
            organization=self.org, author=self.admin, title=f"Synthetic feed item {index}", description="Content",
            status=HealthcareStory.Status.PUBLISHED, moderated_by=self.superadmin, published_at=timezone.now(),
        ) for index in range(8))
        CommunityReaction.objects.create(story=stories[-1], user=self.patient)
        with CaptureQueriesContext(connection) as captured:
            response = self.request("get", "/api/community/feed/?page_size=12", self.patient)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(any(row["liked"] for row in response.data["results"]))
        self.assertLessEqual(len(captured), 6, [query["sql"] for query in captured])

    def test_reactions_bookmarks_comments_reports_persist_and_scope(self):
        reaction = f"/api/community/stories/{self.story.pk}/reaction/"
        self.assertEqual(self.request("post", reaction, self.patient).status_code, 200)
        self.assertEqual(self.request("post", reaction, self.patient).data["count"], 1)
        self.request("delete", reaction, self.patient)
        self.assertFalse(CommunityReaction.objects.filter(story=self.story, user=self.patient).exists())
        bookmark = f"/api/community/stories/{self.story.pk}/bookmark/"
        self.request("post", bookmark, self.patient)
        self.assertEqual(CommunityBookmark.objects.filter(story=self.story, user=self.patient).count(), 1)
        parent = self.request("post", f"/api/community/stories/{self.story.pk}/comments/", self.patient,
                              {"body": "Synthetic comment."})
        self.assertEqual(parent.status_code, 201)
        reply = self.request("post", f"/api/community/stories/{self.story.pk}/comments/", self.doctor_user,
                             {"body": "Synthetic reply.", "parent_id": parent.data["id"]})
        self.assertEqual(reply.status_code, 201)
        report = self.request("post", "/api/community/reports/", self.patient,
                              {"comment_id": parent.data["id"], "reason": "PRIVACY"})
        self.assertEqual(report.status_code, 201)
        self.assertEqual(CommunityReport.objects.count(), 1)
        self.assertEqual(CommunityComment.objects.filter(story=self.story).count(), 2)
        self.assertEqual(self.request("post", f"/api/community/stories/{self.story.pk}/comments/", self.patient,
                                      {"body": "x" * 2001}).status_code, 400)

    def test_verified_professional_draft_is_private_until_moderated(self):
        response = self.request("post", "/api/community/articles/", self.doctor_user,
                                {"title": "Synthetic article", "description": "Evidence based synthetic text"})
        self.assertEqual(response.status_code, 201, response.data)
        story_id = response.data["story"]["id"]
        version = response.data["story"]["updated_at"]
        saved = self.request("patch", f"/api/community/articles/{story_id}/", self.doctor_user,
                             {"title": "Updated synthetic article", "expected_version": version})
        self.assertEqual(saved.status_code, 200, saved.data)
        stale = self.request("patch", f"/api/community/articles/{story_id}/", self.doctor_user,
                             {"title": "Stale edit", "expected_version": version})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.request("patch", f"/api/community/articles/{story_id}/", self.doctor_user,
                                      {"status": "PENDING_REVIEW", "expected_version": saved.data["story"]["updated_at"]}).status_code, 200)
        self.assertEqual(self.request("get", f"/api/public/stories/{story_id}/").status_code, 404)
        decision = self.request("post", "/api/superadmin/community/moderation/", self.superadmin,
                                {"kind": "story", "id": story_id, "action": "APPROVE", "reason": "Reviewed synthetic content."})
        self.assertEqual(decision.status_code, 200, decision.data)
        self.assertEqual(self.request("get", f"/api/public/stories/{story_id}/").status_code, 200)
        self.doctor.is_verified = False
        self.doctor.save(update_fields=["is_verified"])
        denied = self.request("post", "/api/community/articles/", self.doctor_user,
                              {"title": "Denied", "description": "Unverified"})
        self.assertEqual(denied.status_code, 403)

    def test_only_platform_moderator_can_action_report_with_reason(self):
        report = self.request("post", "/api/community/reports/", self.patient,
                              {"story_id": self.story.pk, "reason": "SPAM"})
        self.assertEqual(report.status_code, 201)
        denied = self.request("post", "/api/superadmin/community/moderation/", self.admin,
                              {"kind": "report", "id": report.data["id"], "action": "ACTION", "reason": "Reason."})
        self.assertEqual(denied.status_code, 403)
        actioned = self.request("post", "/api/superadmin/community/moderation/", self.superadmin,
                                {"kind": "report", "id": report.data["id"], "action": "ACTION", "reason": "Reviewed."})
        self.assertEqual(actioned.status_code, 200, actioned.data)
        self.story.refresh_from_db()
        self.assertEqual(self.story.status, HealthcareStory.Status.ARCHIVED)

    def test_review_requires_own_completed_interaction_and_is_moderated(self):
        appointment = Appointment.objects.get(patient=self.patient, status=Appointment.Status.COMPLETED)
        missing_consent = self.request("post", "/api/public/reviews/", self.patient,
            {"appointment_id": appointment.pk, "target": "doctor", "target_id": self.doctor.pk, "rating": 5})
        self.assertEqual(missing_consent.status_code, 400)
        response = self.request("post", "/api/public/reviews/", self.patient,
                                {"appointment_id": appointment.pk, "target": "doctor", "target_id": self.doctor.pk,
                                 "rating": 5, "body": "Synthetic review.", "public_consent_confirmed": True})
        self.assertEqual(response.status_code, 201, response.data)
        review_id = response.data["id"]
        duplicate = self.request("post", "/api/public/reviews/", self.patient,
                                 {"appointment_id": appointment.pk, "target": "doctor", "target_id": self.doctor.pk,
                                  "rating": 4, "body": "Duplicate", "public_consent_confirmed": True})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(self.request("get", f"/api/public/reviews/?target=doctor&target_id={self.doctor.pk}").data["reviews"], [])
        rejected = self.request("post", "/api/superadmin/community/moderation/", self.superadmin,
                                {"kind": "review", "id": review_id, "action": "REJECT", "reason": "Please remove identifying details and resubmit."})
        self.assertEqual(rejected.status_code, 200, rejected.data)
        eligibility = self.request("get", "/api/patient/public-reviews/", self.patient)
        self.assertEqual(eligibility.status_code, 200, eligibility.data)
        self.assertEqual(eligibility.data["submitted_reviews"][0]["moderation_reason"], "Please remove identifying details and resubmit.")
        self.assertEqual(eligibility.data["eligible_interactions"][0]["targets"][0]["type"], "doctor")
        resubmitted = self.request("post", "/api/public/reviews/", self.patient,
            {"appointment_id": appointment.pk, "target": "doctor", "target_id": self.doctor.pk,
             "rating": 4, "body": "Revised synthetic review.", "public_consent_confirmed": True})
        self.assertEqual(resubmitted.status_code, 200, resubmitted.data)
        self.assertEqual(resubmitted.data["id"], review_id)
        approved = self.request("post", "/api/superadmin/community/moderation/", self.superadmin,
                                {"kind": "review", "id": review_id, "action": "APPROVE", "reason": "Eligible synthetic interaction."})
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(len(self.request("get", f"/api/public/reviews/?target=doctor&target_id={self.doctor.pk}").data["reviews"]), 1)
        self.assertEqual(self.request("get", f"/api/public/reviews/?target=doctor&target_id={self.doctor.pk}").data["rating_average"], 4.0)
        organization_review = self.request("post", "/api/public/reviews/", self.patient,
            {"appointment_id": appointment.pk, "target": "organization", "target_id": self.org.pk,
             "rating": 5, "body": "Synthetic organization review.", "public_consent_confirmed": True})
        self.assertEqual(organization_review.status_code, 201, organization_review.data)
        org_approved = self.request("post", "/api/superadmin/community/moderation/", self.superadmin,
            {"kind": "review", "id": organization_review.data["id"], "action": "APPROVE", "reason": "Verified interaction."})
        self.assertEqual(org_approved.status_code, 200, org_approved.data)
        org_summary = self.request("get", f"/api/public/reviews/?target=organization&target_id={self.org.pk}")
        self.assertEqual(org_summary.data["rating_count"], 1)
        self.assertEqual(org_summary.data["rating_average"], 5.0)

    def test_nurse_profile_visibility_is_opt_in_and_verification_gated(self):
        nurse_user = self.user("nurse-public", User.Role.NURSE)
        nurse = NurseProfile.objects.create(user=nurse_user, qualification="RN", license_number="nurse-public-license", is_verified=True)
        OrganizationMembership.objects.create(user=nurse_user, organization=self.org, role=User.Role.NURSE, is_active=True)
        self.assertEqual(self.request("get", "/api/public/nurses/").data["nurses"], [])
        response = self.request("patch", "/api/public/nurses/", nurse_user, {"public_profile_visible": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.request("get", f"/api/public/nurses/{nurse.pk}/").status_code, 200)
        nurse.is_verified = False
        nurse.save(update_fields=["is_verified"])
        self.assertEqual(self.request("get", f"/api/public/nurses/{nurse.pk}/").status_code, 404)

    def test_public_nurse_directory_prefetches_organization_affiliations(self):
        for index in range(6):
            nurse_user = self.user(f"nurse-directory-{index}", User.Role.NURSE)
            NurseProfile.objects.create(user=nurse_user, qualification="RN", license_number=f"nurse-directory-{index}",
                is_verified=True, public_profile_visible=True)
            OrganizationMembership.objects.create(user=nurse_user, organization=self.org, role=User.Role.NURSE, is_active=True)
        with CaptureQueriesContext(connection) as captured:
            response = self.request("get", "/api/public/nurses/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["nurses"]), 6)
        self.assertTrue(all(row["organizations"] for row in response.data["nurses"]))
        sql_queries = [query["sql"] for query in captured
                       if not query["sql"].startswith(("SAVEPOINT", "RELEASE SAVEPOINT"))]
        self.assertLessEqual(len(sql_queries), 2, sql_queries)
