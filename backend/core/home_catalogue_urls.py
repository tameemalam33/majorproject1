from django.urls import path

from . import home_catalogue_views as views


urlpatterns = [
    path("public/home-care/", views.discover_home_care, name="public-home-care"),
    path("organizations/<int:organization_id>/home-care/catalogue/", views.home_care_catalogue, name="home-care-catalogue"),
    path("organizations/<int:organization_id>/home-care/services/", views.create_home_care_service, name="home-care-service-create"),
    path("organizations/<int:organization_id>/home-care/services/<int:item_id>/", views.update_home_care_service, name="home-care-service-update"),
    path("organizations/<int:organization_id>/home-care/coverage/", views.create_home_care_coverage, name="home-care-coverage-create"),
    path("organizations/<int:organization_id>/home-care/coverage/<int:item_id>/", views.update_home_care_coverage, name="home-care-coverage-update"),
    path("organizations/<int:organization_id>/home-care/eligibility/", views.update_home_care_eligibility, name="home-care-eligibility-update"),
]
