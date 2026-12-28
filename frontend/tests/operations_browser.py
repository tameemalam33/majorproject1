"""Sprint 3 Chromium checks against disposable PostgreSQL and synthetic Auth."""
import argparse
import json
import statistics
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from sprint_browser import ORIGIN, ROOT, BrowserAPI, assert_accessible_controls, assert_layout, open_page, seed


expect.set_options(timeout=20000)


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def heading(page, name):
    return page.get_by_role("heading", name=name, exact=True)


def navigate(page, path):
    page.goto(ORIGIN + path)


def screenshots(page, output, stem):
    for width in (390, 768, 1440):
        page.set_viewport_size({"width": width, "height": 950})
        page.evaluate("window.scrollTo(0, 0)")
        assert_layout(page)
        assert_accessible_controls(page)
        if width != 768:
            page.screenshot(path=output / f"{stem}-{width}.png", animations="disabled")


class VerifiedBrowserAPI(BrowserAPI):
    def identity(self, token):
        if not self.user or self.revoked or token != self.session["access_token"]:
            return None
        return SimpleNamespace(
            id=str(self.user.supabase_uid), email=self.user.email, user_metadata={}, email_confirmed_at="synthetic-verified",
        )


def patient_flows(page, api, output, now, clock):
    from django.core.management import call_command

    day = now.date().isoformat()
    navigate(page, "/workspace/patient/medication-reminders")
    button(page, "Add reminder schedule").click()
    modal = page.get_by_role("dialog", name="Add reminder schedule")
    modal.get_by_label("Prescribed medicine").select_option(index=1)
    modal.get_by_label("Start date").fill(day)
    modal.get_by_label("Last day of treatment").fill((now.date() + timedelta(days=1)).isoformat())
    modal.get_by_label("Schedule time zone").fill("UTC")
    modal.get_by_label("Time 1").fill("10:00")
    modal.get_by_role("checkbox", name="I confirm", exact=False).check()
    button(modal, "Save reminder schedule").click()
    expect(page.get_by_text("Reminder schedule saved.", exact=True)).to_be_visible()
    clock[0] = now
    api.executor.submit(call_command, "process_patient_reminders").result()
    api.executor.submit(call_command, "process_patient_reminders").result()
    button(page, "Snooze").first.click()
    button(page.get_by_role("dialog"), "Confirm snooze").click()
    expect(page.get_by_text("Reminder snoozed.", exact=True)).to_be_visible()
    button(page, "Mark taken").first.click()
    expect(page.get_by_text("Medication history updated.", exact=True)).to_be_visible()
    screenshots(page, output, "patient-medication")
    page.set_viewport_size({"width": 1440, "height": 950})

    navigate(page, "/workspace/patient/health-trends")
    expect(page.get_by_text("Measurement dates and sources (2)", exact=True)).to_be_visible()
    page.get_by_text("Measurement dates and sources (2)", exact=True).click()
    expect(page.get_by_text("Mira Shah · Harbour Medical Centre · Clinician record", exact=True).first).to_be_visible()
    screenshots(page, output, "patient-health-trends")
    page.set_viewport_size({"width": 1440, "height": 950})

    navigate(page, "/workspace/patient/emergency-profile")
    page.get_by_label("Blood group").select_option("O+")
    page.get_by_label("Emergency instructions").fill("Synthetic emergency instructions")
    button(page, "Save emergency profile").click()
    expect(page.get_by_text("Emergency profile saved.", exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_label("Blood group")).to_have_value("O+")

    navigate(page, "/workspace/patient/follow-ups")
    expect(page.get_by_text("Synthetic follow-up instructions", exact=True)).to_be_visible()
    button(page, "Set reminder").click()
    modal = page.get_by_role("dialog", name="Schedule follow-up reminder")
    modal.get_by_label("Reminder date and time", exact=False).fill((now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"))
    button(modal, "Save reminder").click()
    expect(page.get_by_text("Follow-up updated.", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Find a follow-up appointment")).to_be_visible()
    button(page, "Mark completed").click()
    button(page.get_by_role("dialog"), "Confirm").click()
    button(page, "Follow-up history").click()
    expect(page.get_by_text("Synthetic follow-up instructions", exact=True)).to_be_visible()

    navigate(page, "/workspace/patient/feedback")
    button(page, "Rate a completed visit").click()
    modal = page.get_by_role("dialog", name="Rate your visit")
    modal.get_by_label("Appointment").select_option(index=1)
    for label in ("Overall service", "Waiting time", "Professionalism"):
        modal.get_by_label(label).select_option("4")
    button(modal, "Submit feedback").click()
    expect(page.get_by_text("Feedback submitted.", exact=True)).to_be_visible()
    button(page, "Submit a complaint").click()
    modal = page.get_by_role("dialog", name="Submit a private complaint")
    modal.get_by_label("Appointment").select_option(index=1)
    modal.get_by_label("Subject").fill("Synthetic service concern")
    modal.get_by_label("What happened?").fill("Synthetic request for a private response.")
    button(modal, "Submit complaint").click()
    expect(page.get_by_text("Private complaint submitted.", exact=True)).to_be_visible()

    navigate(page, "/workspace/patient/notifications")
    expect(page.get_by_text("Medication reminder", exact=True)).to_have_count(1)
    button(page, "Mark all listed and earlier as read").click()
    button(page, "Read only").click()
    expect(page.get_by_text("Medication reminder", exact=True)).to_have_count(1)
    button(page, "Notification preferences").click()
    page.get_by_role("checkbox", name="Medication reminders", exact=True).uncheck()
    button(page, "Save preferences").click()
    expect(page.get_by_text("Preferences saved.", exact=True)).to_be_visible()


def organization_flows(page, data, output):
    org = f"?organization={data.first.pk}"
    navigate(page, "/workspace/organization/complaints" + org)
    button(page, "Respond to complaint").click()
    modal = page.get_by_role("dialog", name="Respond to complaint")
    modal.get_by_label("Status").select_option("IN_REVIEW")
    modal.get_by_label("Response to the patient").fill("Synthetic response from the organization.")
    button(modal, "Save response").click()
    expect(page.get_by_text("Complaint response saved.", exact=True)).to_be_visible()

    navigate(page, "/workspace/organization/announcements" + org)
    button(page, "New announcement").click()
    modal = page.get_by_role("dialog", name="New announcement")
    modal.get_by_label("Title").fill("Synthetic reception notice")
    modal.get_by_label("Announcement", exact=True).fill("Synthetic operational update.")
    modal.get_by_label("Staff role").select_option("RECEPTIONIST")
    button(modal, "Save announcement").click()
    expect(page.get_by_text("Announcement saved.", exact=True)).to_be_visible()

    navigate(page, "/workspace/organization/analytics" + org)
    expect(heading(page, "Operational analytics")).to_be_visible()
    expect(page.get_by_text("Scheduling utilization", exact=True).first).to_be_visible()
    screenshots(page, output, "organization-analytics")


def invite_new_receptionist(browser, admin, dist, data):
    invited = SimpleNamespace(email="new-reception@example.test", supabase_uid=uuid4())
    data.users["INVITED"] = invited
    navigate(admin, f"/workspace/organization/staff-invitations?organization={data.first.pk}")
    button(admin, "Invite staff").click()
    modal = admin.get_by_role("dialog", name="Invite staff")
    modal.get_by_label("Work email").fill(invited.email)
    modal.get_by_role("combobox").select_option("RECEPTIONIST")
    button(modal, "Create invitation").click()
    share = admin.get_by_role("dialog", name="Share staff invitation")
    target = share.get_by_label("Invitation link").input_value()
    button(share, "Done").click()
    api = VerifiedBrowserAPI(data, dist, "INVITED")
    context, page = open_page(browser, api)
    page.set_default_timeout(20000)
    try:
        page.goto(target)
        page.get_by_label("Email address").fill(invited.email)
        page.get_by_label("Password").fill("browser-test-password")
        button(page, "Sign in").click()
        page.get_by_label("Full name").fill("Synthetic invited receptionist")
        assert not api.requests["POST /api/profile/sync/"]
        button(page, "Accept invitation").click()
        expect(heading(page, "Reception overview")).to_be_visible(timeout=15000)
        assert len(api.requests["POST /api/staff-invitations/accept/"]) == 1 and not api.errors
    finally:
        context.close()
        api.close()


def reception_flows(page, data, output, now):
    own = f"?organization={data.first.pk}"
    navigate(page, "/workspace/receptionist/check-in" + own)
    expect(heading(page, "Patient check-in")).to_be_visible()
    button(page, "Check in").click()
    button(page.get_by_role("dialog", name="Check in"), "Confirm").click()
    expect(page.get_by_text("Checked in", exact=True)).to_be_visible()
    button(page, "Mark waiting").click()
    button(page.get_by_role("dialog", name="Mark waiting"), "Confirm").click()
    expect(page.get_by_text("Waiting", exact=True)).to_be_visible()
    expect(button(page, "Start consultation")).to_have_count(0)
    screenshots(page, output, "reception-check-in")
    page.set_viewport_size({"width": 1440, "height": 950})

    navigate(page, "/workspace/receptionist/appointments" + own)
    button(page, "Book appointment").click()
    modal = page.get_by_role("dialog", name="Book a facility visit")
    modal.get_by_role("combobox").first.select_option(str(data.doctor.pk))
    modal.get_by_label("Appointment date", exact=True).fill((now.date() + timedelta(days=2)).isoformat())
    modal.get_by_role("radio", name="9:00 am", exact=True).check()
    modal.get_by_label("Patient account email").fill(data.users["PATIENT"].email)
    modal.get_by_label("Patient account phone").fill(data.users["PATIENT"].phone_number)
    modal.get_by_label("Patient name").fill("Synthetic patient")
    modal.get_by_label("Patient age").fill("35")
    modal.get_by_label("Patient gender").select_option("Other")
    button(modal, "Request appointment").click()
    expect(page.get_by_text("Appointment requested. Awaiting doctor confirmation.", exact=True)).to_be_visible()
    button(page, "Reschedule").click()
    modal = page.get_by_role("dialog", name="Reschedule facility visit")
    modal.get_by_role("radio", name="9:30 am", exact=True).check()
    button(modal, "Confirm reschedule").click()
    expect(page.get_by_text("Appointment rescheduled.", exact=True)).to_be_visible()

    navigate(page, "/workspace/receptionist/announcements" + own)
    expect(heading(page, "Synthetic reception notice")).to_be_visible()
    button(page, "Mark as read").click()
    expect(page.get_by_text("Announcement marked read.", exact=True)).to_be_visible()
    navigate(page, "/workspace/receptionist/staff-roster" + own)
    expect(heading(page, "Staff availability")).to_be_visible()
    expect(heading(page, "Shifts")).to_be_visible()
    expect(button(page, "Add shift")).to_have_count(0)


def setup_data(now):
    from core.models import Appointment, DoctorAvailability, FollowUpRecommendation, OrganizationMembership, PatientVitals, Prescription, User

    data = seed()
    patient = data.users["PATIENT"]
    patient.phone_number = "+919876543210"
    patient.save(update_fields=["phone_number"])
    coordinator = User.objects.create_user(
        username="reception-synthetic", email="reception-synthetic@example.test", first_name="Synthetic",
        last_name="Coordinator", role="RECEPTIONIST", supabase_uid=uuid4(),
    )
    data.users["RECEPTIONIST"] = coordinator
    OrganizationMembership.objects.create(user=coordinator, organization=data.first, role="RECEPTIONIST")
    Appointment.objects.filter(status="CONFIRMED").update(start_time=time(12), end_time=time(12, 30))
    visit = Appointment.objects.get(status="COMPLETED")
    future = now.date() + timedelta(days=2)
    DoctorAvailability.objects.create(
        doctor=data.doctor, organization=data.first, start_time=time(9), end_time=time(11), weekday=future.weekday(),
    )
    Prescription.objects.create(
        patient=patient, doctor=data.doctor, organization=data.first, appointment=visit,
        prescribed_date=now.date(), diagnosis="Synthetic test only",
        medicines=[{"name": "Synthetic medicine", "dosage": "Fixture dose", "frequency": "Fixture schedule", "duration": "2 days"}],
    )
    for offset, systolic in ((2, 117), (1, 121)):
        PatientVitals.objects.create(
            patient=patient, appointment=visit, organization=data.first, recorded_by=data.users["DOCTOR"],
            systolic_bp=systolic, diastolic_bp=76, recorded_at=now - timedelta(days=offset),
        )
    FollowUpRecommendation.objects.create(
        appointment=visit, recommended_date=now.date() + timedelta(days=7), instructions="Synthetic follow-up instructions",
    )
    return data


def run(browser, dist, output, now, data, clock):
    apis, contexts = {}, []

    def page_for(role):
        api = VerifiedBrowserAPI(data, dist, role)
        apis[role] = api
        if role != "RECEPTIONIST":
            context, page = open_page(browser, api, role)
        else:
            context, page = open_page(browser, api)
            page.set_default_timeout(20000)
            navigate(page, "/workspace/receptionist/overview")
            page.get_by_label("Email address").fill(api.user.email)
            page.get_by_label("Password", exact=True).fill("browser-test-password")
            button(page, "Sign in").click()
            expect(page.locator(".workspace-main")).to_be_visible()
        contexts.append(context)
        page.set_default_timeout(20000)
        return page, api

    try:
        patient, patient_api = page_for("PATIENT")
        patient_flows(patient, patient_api, output, now, clock)
        print("Verified patient medication, trends, emergency profile, follow-ups, feedback and notifications.", flush=True)
        admin, _ = page_for("ORGANIZATION_ADMIN")
        organization_flows(admin, data, output)
        invite_new_receptionist(browser, admin, dist, data)
        print("Verified organization complaints, announcement publication, analytics and receptionist invitation acceptance.", flush=True)
        reception, _ = page_for("RECEPTIONIST")
        reception_flows(reception, data, output, now)
        print("Verified receptionist check-in, queue, booking, rescheduling, announcements and availability.", flush=True)
        assert not any(api.errors for api in apis.values()), {role: api.errors for role, api in apis.items()}
        for prefix in ("GET /api/patient/medication-adherence/", "GET /api/patient/health-trends/", "GET /api/reception/", "GET /api/organization/"):
            measured = [value for api in apis.values() for route, values in api.requests.items() if route.startswith(prefix) for value in values]
            if measured:
                print(json.dumps({"prefix": prefix, "requests": len(measured),
                                  "median_ms": round(statistics.median(ms for _, ms in measured), 1),
                                  "max_queries": max(count for count, _ in measured)}), flush=True)
    finally:
        for context in contexts:
            context.close()
        for api in apis.values():
            api.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", required=True)
    parser.add_argument("--cluster", required=True, type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "phase-6cd" / "screenshots")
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
    settings.DATABASES["default"]["TEST"]["NAME"] = f"test_mediqo_sprint3_browser_{uuid4().hex[:8]}"
    databases = setup_databases(verbosity=0, interactive=False)
    try:
        args.output.mkdir(parents=True, exist_ok=True)
        now = datetime.combine(datetime.now(timezone.utc).date(), time(11), tzinfo=timezone.utc)
        clock = [now.replace(hour=9)]
        with patch("django.utils.timezone.now", side_effect=lambda: clock[0]):
            data = setup_data(now)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=args.browser)
                run(browser, args.dist, args.output, now, data, clock)
                browser.close()
    finally:
        teardown_databases(databases, verbosity=0)


if __name__ == "__main__":
    main()
