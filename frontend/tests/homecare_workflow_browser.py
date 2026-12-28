"""Exercise the Home Care workflow against isolated Django/PostgreSQL in Chromium."""
import argparse
import json
import statistics
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from sprint_browser import BrowserAPI, ORIGIN, ROOT, assert_accessible_controls, assert_layout, open_page, seed


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def heading(page, name):
    return page.get_by_role("heading", name=name, exact=True)


def capture(page, output, stem):
    width = page.viewport_size["width"]
    page.evaluate("scrollTo(0, 0)")
    assert_layout(page)
    assert_accessible_controls(page)
    page.screenshot(path=output / f"{stem}-{width}.png", animations="disabled")


def confirm(page, action, *, title=None):
    button(page, action).click()
    modal = page.get_by_role("dialog", name=title or action)
    button(modal, title or action).click()


def patient_request(page, starts_at):
    page.goto(ORIGIN + "/home-care")
    expect(heading(page, "Synthetic nursing service")).to_be_visible()
    button(page, "Request Home Care").click()
    expect(heading(page, "Service address and contact")).to_be_visible()
    for label, value in (
        ("Patient name", "Synthetic patient"), ("Age", "35"), ("Contact phone", "+919876543210"),
        ("Visit address", "Synthetic private address"), ("Locality", "Sample Ward"), ("Postal code", "400001"),
        ("Reason for requesting care", "Synthetic intake"),
    ):
        page.get_by_label(label, exact=True).fill(value)
    page.get_by_label("Gender").select_option("OTHER")
    button(page, "Continue").click()
    page.get_by_label("Preferred visit date and time", exact=False).fill(starts_at.strftime("%Y-%m-%dT%H:%M"))
    page.get_by_role("checkbox", name="Request a clinical review for recurring visits").check()
    button(page, "Continue").click()
    expect(heading(page, "Review your Home Care request")).to_be_visible()
    page.get_by_role("checkbox", name="I am requesting routine care", exact=False).check()
    button(page, "Submit Home Care request").click()
    expect(page.get_by_text("Home Care request submitted.", exact=True)).to_be_visible()
    return int(page.url.rsplit("visit=", 1)[1])


def run(browser, data, dist, output, clock, starts_at, width):
    from django.core.management import call_command
    from core.models import HomeCareOccurrence, HomeCareVisit

    contexts, apis = [], {}

    def page_for(role):
        api = BrowserAPI(data, dist, role)
        apis[role] = api
        if role != "RECEPTIONIST":
            context, page = open_page(browser, api, role, width=width)
        else:
            context, page = open_page(browser, api, width=width)
            page.goto(ORIGIN + "/workspace/receptionist/overview")
            page.get_by_label("Email address").fill(api.user.email)
            page.get_by_label("Password", exact=True).fill("browser-test-password")
            button(page, "Sign in").click()
            expect(page.locator(".workspace-main")).to_be_visible()
        contexts.append(context)
        page.set_default_timeout(20000)
        return page

    def visit_path(role, identifier, organization=None):
        query = f"organization={organization}&" if organization else ""
        return f"{ORIGIN}/workspace/{role}/home-care?{query}visit={identifier}"

    try:
        patient = page_for("PATIENT")
        identifier = patient_request(patient, starts_at)
        capture(patient, output, "home-care-request")

        doctor = page_for("DOCTOR")
        doctor.goto(visit_path("doctor", identifier, data.first.pk))
        expect(doctor.get_by_text("Synthetic intake", exact=True)).to_have_count(0)
        confirm(doctor, "Start assessment")
        expect(doctor.get_by_text("Synthetic intake", exact=True)).to_be_visible()
        button(doctor, "Approve Home Care").click()
        review = doctor.get_by_role("dialog", name="Approve Home Care")
        review.get_by_label("Clinical assessment").fill("Synthetic clinician review")
        review.get_by_label("Authorized care instructions").fill("Synthetic approved observations")
        review.get_by_label("Clinical authorization ends", exact=False).fill((starts_at.date() + timedelta(days=5)).isoformat())
        button(review, "Approve Home Care").click()
        expect(doctor.get_by_text("Awaiting assignment", exact=True)).to_be_visible()

        desk = page_for("RECEPTIONIST")
        desk.goto(visit_path("receptionist", identifier, data.second.pk))
        expect(desk.get_by_text("Home Care visit unavailable.", exact=True)).to_be_visible()
        desk.goto(visit_path("receptionist", identifier, data.first.pk))
        expect(desk.get_by_text("Synthetic private address", exact=True)).to_have_count(0)
        expect(button(desk, "Approve Home Care")).to_have_count(0)
        button(desk, "Propose professional").click()
        proposal = desk.get_by_role("dialog", name="Propose professional")
        button(proposal, "Find eligible professionals").click()
        proposal.get_by_role("combobox").select_option(label="Leena Thomas")
        button(proposal, "Send proposal").click()
        expect(desk.get_by_text("Awaiting professional", exact=True)).to_be_visible()
        capture(desk, output, "home-care-dispatch")

        nurse = page_for("NURSE")
        nurse.goto(visit_path("nurse", identifier, data.first.pk))
        expect(nurse.get_by_text("Synthetic private address", exact=True)).to_have_count(0)
        confirm(nurse, "Accept assignment")
        expect(nurse.get_by_text("Awaiting patient confirmation", exact=True)).to_be_visible()

        patient.reload()
        button(patient, "Confirm visit and charges").click()
        consent = patient.get_by_role("dialog", name="Confirm visit and charges")
        expect(consent.get_by_text("INR", exact=False).first).to_be_visible()
        consent.get_by_role("checkbox", name="I confirm the professional", exact=False).check()
        button(consent, "Confirm visit and charges").click()
        code_block = patient.locator(".clinical-encounter").filter(has_text="Visit verification code")
        expect(code_block).to_be_visible()
        identity_code = code_block.locator("p").first.inner_text()

        clock[0] = starts_at
        nurse.reload()
        confirm(nurse, "Mark arrived")
        button(nurse, "Verify identity and start care").click()
        identity = nurse.get_by_role("dialog", name="Verify identity and start care")
        identity.get_by_label("Patient verification code").fill(identity_code)
        button(identity, "Verify identity and start care").click()
        expect(heading(nurse, "Assigned care task")).to_be_visible()
        button(nurse, "Record vitals").click()
        vitals = nurse.get_by_role("dialog", name="Record vitals")
        vitals.get_by_label("Respiratory rate (breaths/min)").fill("16")
        button(vitals, "Save vitals").click()
        expect(nurse.get_by_text("Vitals recorded.", exact=True)).to_be_visible()
        button(nurse, "Update task").click()
        task = nurse.get_by_role("dialog", name="Update care task")
        task.get_by_label("Task status").select_option("COMPLETED")
        task.get_by_label("Add a care observation (optional)").fill("Synthetic observed outcome")
        button(task, "Save task update").click()
        expect(nurse.get_by_text("Task completed.", exact=True)).to_be_visible()
        capture(nurse, output, "home-care-nurse")
        confirm(nurse, "Complete Home Care visit")
        expect(heading(nurse, "Final charge summary")).to_be_visible()

        patient.reload()
        expect(heading(patient, "Final charge summary")).to_be_visible()
        expect(patient.get_by_text("16 breaths/min", exact=True)).to_be_visible()
        expect(patient.get_by_text("Synthetic observed outcome", exact=True)).to_be_visible()
        visit = apis["PATIENT"].executor.submit(HomeCareVisit.objects.get, pk=identifier).result()
        patient.get_by_role("link", name="Leave feedback or submit a complaint").click()
        button(patient, "Rate a completed visit").click()
        rating = patient.get_by_role("dialog", name="Rate your visit")
        rating.get_by_label("Appointment").select_option(str(visit.clinical_appointment_id))
        for label in ("Overall service", "Punctuality", "Professionalism"):
            rating.get_by_label(label).select_option("5")
        button(rating, "Submit feedback").click()
        expect(patient.get_by_text("Feedback submitted.", exact=True)).to_be_visible()

        doctor.reload()
        button(doctor, "Manage recurring care").click()
        button(doctor, "Propose recurring plan").click()
        recurrence = doctor.get_by_role("dialog", name="Propose recurring Home Care")
        next_start = starts_at + timedelta(days=1)
        day = next_start.date().isoformat()
        recurrence.get_by_label("First visit date").fill(day)
        recurrence.get_by_label("Treatment end date").fill(day)
        recurrence.get_by_role("checkbox", name=next_start.strftime("%A")).check()
        recurrence.locator('input[type="time"]').fill(next_start.strftime("%H:%M"))
        button(recurrence, "Send recurring proposal").click()
        expect(doctor.get_by_text("Plan proposed for patient confirmation.", exact=True)).to_be_visible()
        patient.goto(ORIGIN + "/workspace/patient/home-care?plans")
        confirm(patient, "Confirm recurring plan")
        expect(patient.get_by_text("Recurring plan updated.", exact=True)).to_be_visible()
        worker = apis["PATIENT"].executor
        worker.submit(call_command, "process_home_care_recurrences").result()
        worker.submit(call_command, "process_home_care_recurrences").result()
        occurrences = HomeCareOccurrence.objects.filter(plan__source_visit_id=identifier, visit__isnull=False)
        assert worker.submit(occurrences.count).result() == 1
        patient.reload()
        button(patient, "View occurrences").click()
        expect(patient.get_by_role("dialog", name="Recurring visits")).to_be_visible()
        expect(button(patient, "View visit")).to_be_visible()
        capture(patient, output, "home-care-recurring")
        assert not any(api.errors for api in apis.values()), {role: api.errors for role, api in apis.items()}
        requests = [sample for api in apis.values() for key, samples in api.requests.items()
                    if key.startswith("GET /api/home-care/visits/") for sample in samples]
        print(json.dumps({"width": width, "homecare_get_requests": len(requests), "median_ms": round(statistics.median(ms for _, ms in requests), 1),
                          "max_sql_queries": max(queries for queries, _ in requests)}))
        print("Home Care request, assessment, dispatch, identity, nursing, completion, feedback and recurring generation passed.")
    finally:
        for context in contexts:
            context.close()
        for api in apis.values():
            api.close()


def seed_home_care(starts_at):
    from core.models import HomeCareCoverage, HomeCareEligibility, HomeCareService, OrganizationMembership, StaffShift, User

    data = seed()
    receptionist = User.objects.create_user(
        username="synthetic-reception", email="reception@example.test", role="RECEPTIONIST", supabase_uid=uuid4(),
    )
    data.users["RECEPTIONIST"] = receptionist
    for organization in (data.first, data.second):
        OrganizationMembership.objects.create(organization=organization, user=receptionist, role="RECEPTIONIST")
    service = HomeCareService.objects.create(
        organization=data.first, name="Synthetic nursing service", description="Synthetic service for the browser check",
        professional_role="NURSE", is_active=True, duration_minutes=30, recurring_eligible=True,
        operating_hours={str(day): [{"start": "08:00", "end": "18:00"}] for day in range(7)},
        service_fee="100.00", professional_fee="40.00",
    )
    HomeCareCoverage.objects.create(
        organization=data.first, locality="Sample Ward", postal_code="400001", travel_buffer_minutes=15, travel_fee="20.00",
        is_active=True,
    )
    nurse = data.users["NURSE"]
    HomeCareEligibility.objects.create(
        service=service, membership=OrganizationMembership.objects.get(organization=data.first, user=nurse),
        qualification_snapshot=nurse.nurse_profile.qualification,
    )
    for start in (starts_at, starts_at + timedelta(days=1)):
        StaffShift.objects.create(
            organization=data.first, staff=nurse, assigned_by=data.users["ORGANIZATION_ADMIN"],
            starts_at=start - timedelta(hours=1), ends_at=start + timedelta(hours=3),
            timezone="UTC", kind=StaffShift.Kind.CUSTOM,
        )
    return data


def main():
    expect.set_options(timeout=20000)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", required=True)
    parser.add_argument("--cluster", required=True, type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--width", type=int, choices=(390, 768, 1440), default=1440)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "backend"))
    import django
    from django.conf import settings
    from django.db import connection
    from django.test.utils import setup_databases, teardown_databases

    django.setup()
    assert connection.vendor == "postgresql" and connection.settings_dict["HOST"] == "127.0.0.1"
    assert settings.SUPABASE_URL == "https://auth.mediqo.test"
    with connection.cursor() as cursor:
        cursor.execute("SHOW data_directory")
        assert Path(cursor.fetchone()[0]).resolve() == args.cluster.resolve()
    settings.DATABASES["default"]["TEST"]["NAME"] = f"test_mediqo_s4_workflow_{uuid4().hex[:8]}"
    databases = setup_databases(verbosity=0, interactive=False)
    try:
        now = datetime.combine(datetime.now(timezone.utc).date(), time(8), tzinfo=timezone.utc)
        starts = now + timedelta(days=1, hours=2)
        clock = [now]
        args.output.mkdir(parents=True, exist_ok=True)
        with patch("django.utils.timezone.now", side_effect=lambda: clock[0]):
            data = seed_home_care(starts)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=args.browser)
                run(browser, data, args.dist, args.output, clock, starts, args.width)
                browser.close()
    finally:
        teardown_databases(databases, verbosity=0)


if __name__ == "__main__":
    main()
