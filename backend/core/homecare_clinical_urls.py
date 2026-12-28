from django.urls import path

from . import homecare_clinical_views as views


urlpatterns = [
    path("home-care/visits/<int:visit_id>/clinical/", views.home_care_clinical, name="home-care-clinical"),
    path("home-care/visits/<int:visit_id>/administration/", views.home_care_administration, name="home-care-administration"),
    path("home-care/visits/<int:visit_id>/escalations/", views.home_care_escalation, name="home-care-escalation"),
    path("home-care/visits/<int:visit_id>/escalations/<int:escalation_id>/", views.home_care_escalation_response,
         name="home-care-escalation-response"),
]
