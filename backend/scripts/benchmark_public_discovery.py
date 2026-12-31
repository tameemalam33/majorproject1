"""Rollback-only synthetic PostgreSQL benchmark for public discovery endpoints."""

import json
import os
import statistics
import time
from datetime import time as day_time, timedelta
from uuid import uuid4

if os.environ.get("MEDIQO_SYNTHETIC_BENCHMARK") != "1":
    raise SystemExit("Refusing to run without the disposable benchmark guard.")

import django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from django.conf import settings
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from unittest.mock import patch

if connection.vendor != "postgresql" or settings.DATABASES["default"].get("HOST") != "127.0.0.1":
    raise SystemExit("Refusing to run outside loopback PostgreSQL.")

from core.models import Appointment, DoctorAvailability, DoctorProfile, HealthcareStory, Organization, OrganizationMembership, User
from core.patient_hub_models import AppointmentFeedback
from core.community_models import CommunityBookmark, CommunityReaction, PublicHealthcareReview


def measured(client, method, path, payload=None, repetitions=9):
    def invoke():
        if method == "POST":
            response = client.post(path, payload, format="json")
        else:
            response = client.get(path)
        if response.status_code != 200:
            raise RuntimeError(f"Synthetic benchmark request failed with HTTP {response.status_code}.")

    started = time.perf_counter()
    invoke()
    initial_ms = (time.perf_counter() - started) * 1000
    with CaptureQueriesContext(connection) as captured:
        invoke()
    query_count = len(captured)
    samples = []
    for _ in range(repetitions):
        started = time.perf_counter()
        invoke()
        samples.append((time.perf_counter() - started) * 1000)
    return {
        "initial_ms": round(initial_ms, 2),
        "warm_median_ms": round(statistics.median(samples), 2),
        "warm_p95_ms": round(sorted(samples)[max(0, int(len(samples) * 0.95) - 1)], 2),
        "warm_samples": len(samples),
        "queries_per_warm_request": query_count,
    }


with transaction.atomic():
    suffix = timezone.now().strftime("%H%M%S%f")
    owner = User.objects.create_user(
        username=f"synth_owner_{suffix}", email=f"synth_owner_{suffix}@example.invalid",
        role=User.Role.SUPER_ADMIN, is_staff=True,
    )
    patient = User.objects.create_user(
        username=f"synth_patient_{suffix}", email=f"synth_patient_{suffix}@example.invalid",
        role=User.Role.PATIENT, supabase_uid=uuid4(),
    )
    organizations = [Organization(
        name=f"Synthetic Clinic {suffix}-{index}", organization_type=Organization.OrganizationType.CLINIC,
        registration_number=f"SYNTH-{suffix}-{index}", email=f"synth-{suffix}-{index}@example.invalid",
        phone_number="", address_line=f"Synthetic Block {index}", city="Hyderabad", state="Telangana",
        postal_code="500000", latitude=17.385 + index * 0.002, longitude=78.4867 + index * 0.002,
        verification_status=Organization.VerificationStatus.APPROVED, created_by=owner,
    ) for index in range(10)]
    Organization.objects.bulk_create(organizations)
    organizations = list(Organization.objects.filter(registration_number__startswith=f"SYNTH-{suffix}-").order_by("pk"))
    users = [User(
        username=f"synth_doc_{suffix}_{index}", email=f"synth-doc-{suffix}-{index}@example.invalid",
        first_name=f"Synthetic{index:03d}", last_name="Clinician", role=User.Role.DOCTOR, is_active=True,
    ) for index in range(160)]
    User.objects.bulk_create(users)
    users = list(User.objects.filter(username__startswith=f"synth_doc_{suffix}_").order_by("pk"))
    doctors = [DoctorProfile(
        user=user, specialization=("Cardiology" if index % 3 == 0 else "General Medicine"),
        qualification="MBBS", license_number=f"SYNTH-LIC-{suffix}-{index}", experience_years=index % 35,
        consultation_fee=500 + index, bio="Synthetic benchmark profile.", is_verified=True,
    ) for index, user in enumerate(users)]
    DoctorProfile.objects.bulk_create(doctors)
    doctors = list(DoctorProfile.objects.filter(user__username__startswith=f"synth_doc_{suffix}_").order_by("pk"))
    OrganizationMembership.objects.bulk_create([
        OrganizationMembership(organization=organizations[index % len(organizations)], user=doctor.user,
                               role=OrganizationMembership.MembershipRole.DOCTOR, is_active=True)
        for index, doctor in enumerate(doctors)
    ])
    DoctorAvailability.objects.bulk_create([
        DoctorAvailability(doctor=doctor, organization=organizations[index % len(organizations)], weekday=weekday,
                           start_time=day_time(23, 0), end_time=day_time(23, 30), slot_duration_minutes=30, is_active=True)
        for index, doctor in enumerate(doctors) for weekday in range(7)
    ])
    prior_day = timezone.localdate() - timedelta(days=1)
    appointments = []
    for index, doctor in enumerate(doctors):
        for review in range(5):
            appointments.append(Appointment(
                patient=patient, doctor=doctor, organization=organizations[index % len(organizations)],
                appointment_date=prior_day, start_time=day_time(9, review * 10), end_time=day_time(9, review * 10 + 5),
                patient_name="Synthetic Patient", patient_age=30, patient_gender="UNSPECIFIED", patient_phone="",
                reason_for_visit="Synthetic benchmark only", status=Appointment.Status.COMPLETED,
            ))
    Appointment.objects.bulk_create(appointments)
    appointments = list(Appointment.objects.filter(patient=patient, reason_for_visit="Synthetic benchmark only").order_by("pk"))
    AppointmentFeedback.objects.bulk_create([
        AppointmentFeedback(appointment=appointment, service_rating=3 + index % 3,
                            waiting_rating=4, professionalism_rating=4, comments="Synthetic only")
        for index, appointment in enumerate(appointments)
    ])
    PublicHealthcareReview.objects.bulk_create([
        PublicHealthcareReview(appointment=appointment, patient=patient, doctor_id=appointment.doctor_id,
            rating=3 + index % 3, body="Synthetic benchmark review.", public_consent_confirmed=True,
            status=PublicHealthcareReview.Status.PUBLISHED, moderated_by=owner)
        for index, appointment in enumerate(appointments)
    ])

    stories = [HealthcareStory(
        organization=organizations[index % len(organizations)], author=owner,
        title=f"Synthetic healthcare story {suffix}-{index}", description="Synthetic community feed content.",
        category=HealthcareStory.Category.HEALTH_AWARENESS, status=HealthcareStory.Status.PUBLISHED,
        moderated_by=owner,
        published_at=timezone.now(),
    ) for index in range(120)]
    HealthcareStory.objects.bulk_create(stories)
    stories = list(HealthcareStory.objects.filter(title__startswith=f"Synthetic healthcare story {suffix}-").order_by("pk"))
    CommunityReaction.objects.bulk_create([CommunityReaction(story=story, user=patient) for story in stories[-12:]])
    CommunityBookmark.objects.bulk_create([CommunityBookmark(story=story, user=patient) for story in stories[::3]])

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {patient.supabase_uid}")
    rating = measured(client, "GET", "/api/public/doctors/?page=1&page_size=12&sort=top-rated&min_rating=3.5")
    distance = measured(client, "POST", "/api/public/doctors/?page=1&page_size=12", {
        "latitude": 17.385, "longitude": 78.4867, "radius_km": 25, "sort": "distance",
    })
    hospital_distance = measured(client, "POST", "/api/public/hospitals/?page=1&page_size=12", {
        "latitude": 17.385, "longitude": 78.4867, "radius_km": 25, "sort": "distance",
    })
    verified_availability = measured(client, "GET", "/api/public/doctors/?page=1&page_size=12&availability_within_days=7")
    with patch("core.views.get_supabase_user", side_effect=lambda token: type("SyntheticAuthUser", (), {"id": patient.supabase_uid})()):
        probe = client.get("/api/community/feed/?page=1&page_size=12")
        if probe.status_code != 200 or not any(row.get("liked") for row in probe.data.get("results", [])):
            raise RuntimeError("Synthetic authenticated community-feed probe failed.")
        community_feed = measured(client, "GET", "/api/community/feed/?page=1&page_size=12")
    report = {
        "database": "disposable local PostgreSQL 17",
        "synthetic_providers": len(doctors),
        "synthetic_organizations": len(organizations),
        "synthetic_completed_ratings": len(appointments),
        "synthetic_public_reviews": len(appointments),
        "page_size": 12,
        "top_rated_doctors": rating,
        "nearby_doctors": distance,
        "nearby_facilities": hospital_distance,
        "verified_availability": verified_availability,
        "authenticated_community_feed": community_feed,
        "rollback_only": True,
    }
    print(json.dumps(report, sort_keys=True))
    transaction.set_rollback(True)
