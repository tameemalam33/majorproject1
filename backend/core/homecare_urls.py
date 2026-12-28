from django.urls import path

from . import homecare_views


urlpatterns = [
    path("home-care/visits/", homecare_views.visits, name="home-care-visits"),
    path("home-care/visits/<int:visit_id>/", homecare_views.visit_detail, name="home-care-visit"),
    path("home-care/visits/<int:visit_id>/candidates/", homecare_views.candidates, name="home-care-candidates"),
    path("home-care/visits/<int:visit_id>/assessment-orders/", homecare_views.assessment_orders, name="home-care-assessment-orders"),
]
