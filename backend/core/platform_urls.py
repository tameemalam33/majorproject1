from django.urls import path

from . import platform_controls

urlpatterns = [
    path("superadmin/platform/announcements/", platform_controls.platform_announcements, name="platform-announcements"),
    path("superadmin/platform/announcements/<int:announcement_id>/archive/", platform_controls.platform_announcement_archive, name="platform-announcement-archive"),
    path("superadmin/platform/categories/", platform_controls.platform_categories, name="platform-categories"),
    path("superadmin/platform/categories/<int:category_id>/", platform_controls.platform_category_detail, name="platform-category-detail"),
    path("superadmin/platform/controls/", platform_controls.platform_controls, name="platform-controls"),
    path("superadmin/platform/grants/", platform_controls.platform_permission_grants, name="platform-permission-grants"),
    path("superadmin/platform/grants/<int:grant_id>/", platform_controls.platform_permission_grant_detail, name="platform-permission-grant-detail"),
    path("superadmin/platform/system-health/", platform_controls.platform_worker_health, name="platform-system-health"),
    path("health/ready/", platform_controls.public_readiness, name="platform-readiness"),
    path("superadmin/platform/features/", platform_controls.platform_feature, name="platform-feature"),
    path("platform/announcements/", platform_controls.current_announcements, name="current-platform-announcements"),
    path("platform/announcements/<int:announcement_id>/read/", platform_controls.mark_announcement_read, name="platform-announcement-read"),
]
