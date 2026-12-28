"""Exercise Sprint 3 organization workflows with synthetic Django/PostgreSQL data."""

import argparse
from datetime import timedelta
from pathlib import Path
import sys
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from sprint_browser import BrowserAPI, ORIGIN, ROOT, WORKSPACES, assert_accessible_controls, assert_layout, open_page, seed


def open_section(page, role, section, organization_id):
    page.goto(f"{ORIGIN}/workspace/{WORKSPACES[role]}/{section}?organization={organization_id}")


def capture(page, output, name):
    for width in (390, 768, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        page.evaluate("scrollTo(0, 0)")
        assert_layout(page)
        assert_accessible_controls(page)
        page.screenshot(path=output / f"{name}-{width}.png", animations="disabled")


def run(browser, data, dist, output, tomorrow):
    admin_api = BrowserAPI(data, dist, "ORGANIZATION_ADMIN")
    doctor_api = BrowserAPI(data, dist, "DOCTOR")
    contexts = []
    try:
        context, admin = open_page(browser, admin_api, "ORGANIZATION_ADMIN")
        contexts.append(context)
        org = data.first.pk
        open_section(admin, "ORGANIZATION_ADMIN", "staff-invitations", org)
        admin.get_by_role("button", name="Invite staff", exact=True).click()
        invitation = admin.get_by_role("dialog", name="Invite staff")
        invitation.get_by_label("Work email").fill("synthetic-reception@example.test")
        invitation.get_by_role("combobox").select_option("RECEPTIONIST")
        invitation.get_by_role("button", name="Create invitation").click()
        link = admin.get_by_role("dialog", name="Share staff invitation")
        expect(link).to_be_visible()
        assert "/staff-invitation#token=" in link.get_by_label("Invitation link").input_value()
        link.get_by_role("button", name="Done").click()
        expect(admin.get_by_text("synthetic-reception@example.test")).to_be_visible()
        capture(admin, output, "staff-invitations")
        admin.get_by_role("button", name="Cancel invitation").click()
        admin.get_by_role("dialog", name="Cancel invitation?").get_by_role("button", name="Cancel invitation").click()
        expect(admin.get_by_text("Invitation cancelled.", exact=True)).to_be_visible()

        open_section(admin, "ORGANIZATION_ADMIN", "staff-roster", org)
        admin.get_by_label("Roster date").fill(tomorrow)
        admin.get_by_label("View").select_option("day")
        admin.get_by_role("button", name="Add shift").click()
        shift = admin.get_by_role("dialog", name="Add staff shift")
        shift.get_by_label("Staff member").select_option(str(data.doctor.user_id))
        shift.get_by_label("Start date").fill(tomorrow)
        shift.get_by_label("Operational handover (optional)").fill("Synthetic opening checklist")
        shift.get_by_role("button", name="Save shift").click()
        expect(admin.get_by_text("Synthetic opening checklist")).to_be_visible()
        capture(admin, output, "staff-roster")

        open_section(admin, "ORGANIZATION_ADMIN", "announcements", org)
        admin.get_by_role("button", name="New announcement").click()
        notice = admin.get_by_role("dialog", name="New announcement")
        notice.get_by_label("Title", exact=True).fill("Synthetic operations briefing")
        notice.get_by_label("Announcement", exact=True).fill("Synthetic staff notice for the browser flow.")
        notice.get_by_label("Staff role").select_option("DOCTOR")
        notice.get_by_role("button", name="Save announcement").click()
        expect(admin.get_by_role("heading", name="Synthetic operations briefing")).to_be_visible()

        context, doctor = open_page(browser, doctor_api, "DOCTOR")
        contexts.append(context)
        open_section(doctor, "DOCTOR", "announcements", org)
        expect(doctor.get_by_role("heading", name="Synthetic operations briefing")).to_be_visible()
        doctor.get_by_role("button", name="Mark as read").click()
        expect(doctor.get_by_text("Announcement marked read.")).to_be_visible()
        capture(doctor, output, "staff-announcement")

        open_section(admin, "ORGANIZATION_ADMIN", "analytics", org)
        expect(admin.get_by_role("heading", name="Scheduling utilization")).to_be_visible()
        expect(admin.get_by_text("View daily appointment counts")).to_be_visible()
        capture(admin, output, "operational-analytics")
        assert not admin_api.errors and not doctor_api.errors, (admin_api.errors, doctor_api.errors)
        print("Organization invitation, roster, announcement and analytics flows passed at 390, 768 and 1440 px.")
    finally:
        for context in contexts:
            context.close()
        admin_api.close()
        doctor_api.close()


def main():
    expect.set_options(timeout=20000)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", required=True)
    parser.add_argument("--cluster", required=True, type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "backend"))
    import django
    from django.conf import settings
    from django.db import connection
    from django.test.utils import setup_databases, teardown_databases
    from django.utils import timezone

    django.setup()
    assert connection.vendor == "postgresql" and connection.settings_dict["HOST"] == "127.0.0.1"
    assert settings.SUPABASE_URL == "https://auth.mediqo.test"
    with connection.cursor() as cursor:
        cursor.execute("SHOW data_directory")
        assert Path(cursor.fetchone()[0]).resolve() == args.cluster.resolve()
    settings.DATABASES["default"]["TEST"]["NAME"] = f"test_mediqo_org_browser_{uuid4().hex[:8]}"
    databases = setup_databases(verbosity=0, interactive=False)
    try:
        data = seed()
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        args.output.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=args.browser)
            run(browser, data, args.dist, args.output, tomorrow)
            browser.close()
    finally:
        teardown_databases(databases, verbosity=0)


if __name__ == "__main__":
    main()
