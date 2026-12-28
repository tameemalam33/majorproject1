from django.urls import path

from . import home_recurring_views, organization_home_care_analytics


urlpatterns = [
    path("home-care/plans/", home_recurring_views.home_care_plans, name="home-care-plans"),
    path("home-care/plans/<int:plan_id>/", home_recurring_views.home_care_plan_detail, name="home-care-plan-detail"),
    path("organization/<int:organization_id>/home-care/analytics/",
         organization_home_care_analytics.organization_home_care_analytics, name="organization-home-care-analytics"),
    path("superadmin/home-care/analytics/", organization_home_care_analytics.platform_home_care_analytics,
         name="platform-home-care-analytics"),
]
