"""Verify Home Care catalogue mutations and discovery with synthetic Django data."""

import argparse
from pathlib import Path
import statistics
import sys
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from sprint_browser import BrowserAPI, ORIGIN, ROOT, assert_accessible_controls, open_page, seed


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def capture(page, output, name):
    width = page.viewport_size["width"]
    page.evaluate("scrollTo(0, 0)")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.url
    assert_accessible_controls(page)
    page.screenshot(path=output / f"{name}-{width}.png", animations="disabled", full_page=True)


def run(browser, data, dist, output, width):
    admin_api = BrowserAPI(data, dist, "ORGANIZATION_ADMIN")
    public_api = BrowserAPI(data, dist)
    contexts = []
    try:
        context, admin = open_page(browser, admin_api, "ORGANIZATION_ADMIN", width=width)
        contexts.append(context)
        admin.set_default_timeout(20000)
        admin.goto(f"{ORIGIN}/workspace/organization/home-care-configuration?organization={data.first.pk}")
        expect(admin.get_by_role("heading", name="Home Care configuration")).to_be_visible()
        button(admin, "Add coverage area").click()
        area = admin.get_by_role("dialog", name="Add coverage area")
        area.get_by_label("Locality", exact=True).fill("Sample Ward")
        area.get_by_label("Postal code", exact=True).fill("40 0001")
        area.get_by_label("Travel buffer (minutes)", exact=True).fill("20")
        area.get_by_label("Travel fee in Home Care currency", exact=True).fill("19.90")
        area.get_by_label("Travel limitations", exact=True).fill("Coverage uses configured locality boundaries.")
        area.get_by_label("Activate coverage area", exact=True).check()
        button(area, "Save coverage").click()
        expect(admin.get_by_text("Coverage area saved.", exact=True)).to_be_visible()

        button(admin, "Add service").click()
        form = admin.get_by_role("dialog", name="Add service")
        form.get_by_label("Service name", exact=True).fill("Synthetic home nursing")
        form.get_by_label("Description", exact=True).fill("A synthetic service for catalogue verification.")
        form.locator('select[name="professional_role"]').select_option("NURSE")
        form.get_by_label("Duration (minutes)", exact=True).fill("45")
        form.get_by_label("Qualification requirements", exact=True).fill("Verified nursing qualification")
        button(form, "Add Monday window").click()
        form.get_by_label("Monday start time 1", exact=True).fill("09:00")
        form.get_by_label("Monday end time 1", exact=True).fill("15:00")
        form.get_by_label("Service fee", exact=True).fill("100.00")
        form.get_by_label("Professional fee", exact=True).fill("50.20")
        form.get_by_label("Additional fee", exact=True).fill("0.20")
        form.get_by_label("Additional fee description", exact=True).fill("Supplies")
        form.get_by_label("Allow recurring care after clinical approval", exact=True).check()
        form.get_by_label("Activate service", exact=True).check()
        button(form, "Save service").click()
        expect(admin.get_by_text("Home Care service saved.", exact=True)).to_be_visible()

        button(admin, "Approve a professional").click()
        form = admin.get_by_role("dialog", name="Approve a professional")
        form.get_by_role("combobox").nth(0).select_option(label="Synthetic home nursing")
        form.get_by_role("combobox").nth(1).select_option(value=str(data.users["NURSE"].pk))
        form.get_by_role("checkbox").check()
        button(form, "Save approval").click()
        expect(admin.get_by_text("Professional approval saved.", exact=True)).to_be_visible()
        expect(admin.get_by_text("Leena Thomas", exact=True)).to_be_visible()
        capture(admin, output, "home-care-configuration")

        context, guest = open_page(browser, public_api, width=width)
        contexts.append(context)
        guest.set_default_timeout(20000)
        guest.goto(ORIGIN + "/home-care")
        expect(guest.get_by_role("heading", name="Home Care", exact=True)).to_be_visible()
        guest.get_by_label("Locality", exact=True).fill("Sample ward")
        guest.get_by_label("Postal code", exact=True).fill("40 0001")
        button(guest, "Search").click()
        expect(guest.get_by_role("heading", name="Synthetic home nursing", exact=True)).to_be_visible()
        summary = guest.get_by_text("Estimated total", exact=False)
        expect(summary).to_contain_text("170.30")
        expect(summary).to_contain_text("INR")
        expect(guest.get_by_role("link", name="Harbour Medical Centre", exact=True)).to_have_attribute("href", f"/hospitals/{data.first.pk}")
        guest.get_by_text("Operating hours", exact=False).click()
        expect(guest.get_by_text("09:00–15:00", exact=True)).to_be_visible()
        expect(guest.get_by_text("Leena Thomas", exact=True)).not_to_be_visible()
        capture(guest, output, "home-care-discovery")
        guest.get_by_label("Postal code", exact=True).fill("000000")
        button(guest, "Search").click()
        expect(guest.get_by_role("heading", name="No services match this search")).to_be_visible()
        assert not admin_api.errors and not public_api.errors, (admin_api.errors, public_api.errors)

        for api, route in (
            (admin_api, f"GET /api/organizations/{data.first.pk}/home-care/catalogue/"),
            (public_api, "GET /api/public/home-care/"),
        ):
            samples = api.requests[route]
            print(f"{route}: {len(samples)} requests, median {statistics.median(ms for _, ms in samples):.1f} ms, "
                  f"max {max(queries for queries, _ in samples)} SQL queries")
        print(f"Catalogue configuration, scoped eligibility, public search, hours and fees passed at {width} px.")
    finally:
        for context in contexts:
            context.close()
        admin_api.close()
        public_api.close()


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
    settings.DATABASES["default"]["TEST"]["NAME"] = f"test_mediqo_s4_cat_browser_{uuid4().hex[:8]}"
    databases = setup_databases(verbosity=0, interactive=False)
    try:
        data = seed()
        args.output.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=args.browser)
            run(browser, data, args.dist, args.output, args.width)
            browser.close()
    finally:
        teardown_databases(databases, verbosity=0)


if __name__ == "__main__":
    main()
