from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import AuditLog, User
from .platform_models import PlatformAnnouncement, PlatformFeature, PlatformGrant, PlatformPermission, PlatformServiceCategory


class PlatformControlTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="platform-owner", email="owner@example.test",
            role=User.Role.SUPER_ADMIN, is_staff=True, supabase_uid=uuid4())
        cls.settings_admin = User.objects.create_user(username="settings-admin", email="settings@example.test",
            role=User.Role.SUPER_ADMIN, is_staff=True, supabase_uid=uuid4())
        PlatformGrant.objects.create(user=cls.owner, permission=PlatformPermission.OWNER)
        PlatformGrant.objects.create(user=cls.settings_admin, permission=PlatformPermission.SETTINGS)

    def setUp(self):
        def authenticate(token):
            actor = User.objects.filter(supabase_uid=token).first()
            return SimpleNamespace(id=actor.supabase_uid, email=actor.email, user_metadata={}) if actor else None
        auth = patch("core.views.get_supabase_user", side_effect=authenticate)
        auth.start()
        self.addCleanup(auth.stop)

    @staticmethod
    def client_for(actor):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {actor.supabase_uid}")
        return client

    def test_settings_permission_limits_platform_changes(self):
        self.assertEqual(self.client_for(self.settings_admin).get("/api/superadmin/platform/controls/").status_code, 200)
        start = timezone.now()
        response = self.client_for(self.owner).put("/api/superadmin/platform/controls/", {
            "version": 1, "enabled": True, "message": "Planned maintenance", "start_at": start.isoformat(),
            "end_at": (start + timedelta(hours=1)).isoformat(), "blocked_operations": ["new_booking"],
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(AuditLog.objects.filter(
            action=AuditLog.Action.PLATFORM_CASE_CHANGE, target_model="PlatformSettings",
        ).exists())
        audit_response = self.client_for(self.owner).get(
            "/api/superadmin/audit-logs/?action=PLATFORM_CASE_CHANGE",
        )
        self.assertEqual(audit_response.status_code, 200)
        self.assertEqual(audit_response.json()["audit_logs"][0]["action"], AuditLog.Action.PLATFORM_CASE_CHANGE)
        self.assertIn(
            {"value": AuditLog.Action.PLATFORM_CASE_CHANGE, "label": "Platform Governance Change"},
            audit_response.json()["actions"],
        )

    def test_announcement_audience_read_receipt_and_archive(self):
        client = self.client_for(self.owner)
        now = timezone.now()
        response = client.post("/api/superadmin/platform/announcements/", {
            "title": "Synthetic notice", "message": "Synthetic message", "audience": "ALL",
            "publish_at": now.isoformat(), "expires_at": (now + timedelta(days=1)).isoformat(),
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        row = PlatformAnnouncement.objects.get(pk=response.data["id"])
        self.assertEqual(client.post(f"/api/platform/announcements/{row.pk}/read/").status_code, 200)
        self.assertTrue(client.get("/api/platform/announcements/").json()["announcements"][0]["read"])
        self.assertEqual(client.post(f"/api/superadmin/platform/announcements/{row.pk}/archive/").status_code, 200)
        self.assertEqual(client.get("/api/platform/announcements/").json()["announcements"], [])

    def test_category_deactivation_preserves_history_and_feature_is_scoped(self):
        client = self.client_for(self.owner)
        category = client.post("/api/superadmin/platform/categories/", {"name": "Synthetic care"}, format="json")
        self.assertEqual(category.status_code, 201, category.data)
        row = PlatformServiceCategory.objects.get(pk=category.data["id"])
        self.assertEqual(client.patch(f"/api/superadmin/platform/categories/{row.pk}/", {"is_active": False}, format="json").status_code, 200)
        row.refresh_from_db()
        self.assertFalse(row.is_active)
        result = client.post("/api/superadmin/platform/features/", {
            "key": "synthetic_rollout", "organization_id": None, "enabled": False,
        }, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertFalse(PlatformFeature.objects.get(key="synthetic_rollout").enabled)

    def test_permission_grants_are_owner_only_and_protect_the_final_owner(self):
        settings_client = self.client_for(self.settings_admin)
        self.assertEqual(settings_client.get("/api/superadmin/platform/grants/").status_code, 403)
        self.assertEqual(settings_client.post("/api/superadmin/platform/grants/", {
            "user_id": self.settings_admin.pk, "permission": PlatformPermission.ANALYTICS,
        }, format="json").status_code, 403)

        owner_client = self.client_for(self.owner)
        extra_owner = User.objects.create_user(
            username="extra-platform-owner", email="extra-owner@example.test",
            role=User.Role.SUPER_ADMIN, is_staff=True, supabase_uid=uuid4(),
        )
        response = owner_client.post("/api/superadmin/platform/grants/", {
            "user_id": extra_owner.pk, "permission": PlatformPermission.OWNER,
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(owner_client.delete(f"/api/superadmin/platform/grants/{response.data['id']}/").status_code, 200)

        owner_grant = PlatformGrant.objects.get(user=self.owner, permission=PlatformPermission.OWNER)
        blocked = owner_client.delete(f"/api/superadmin/platform/grants/{owner_grant.pk}/")
        self.assertEqual(blocked.status_code, 409)
        self.assertTrue(PlatformGrant.objects.filter(pk=owner_grant.pk).exists())
