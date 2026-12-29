import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const base = process.env.MEDIQO_FRONTEND_URL ?? "http://127.0.0.1:5173";
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const out = path.join(root, "reports", "design-preview", new Date().toISOString().replaceAll(":", "-").replaceAll(".", "-"));
mkdirSync(out, { recursive: true });

const doctors = [
  { id: 9101, name: "Dr. Asha Mehta", specialization: "Cardiology", qualification: "MBBS, MD · Cardiology", experience_years: 14, consultation_fee: "800.00", bio: "Synthetic visual preview only", is_license_verified: true, rating_average: 4.8, rating_count: 126, rating_score: 4.76, profile_picture_url: "", distance_km: 2.4, organizations: [{ id: 71, name: "Mediqo Demo Clinic", type: "CLINIC", city: "Hyderabad", state: "Telangana", address: "Banjara Hills", postal_code: "500034", latitude: "17.4126", longitude: "78.4482" }] },
  { id: 9102, name: "Dr. Rohan Iyer", specialization: "Internal Medicine", qualification: "MBBS, MD · Medicine", experience_years: 9, consultation_fee: "600.00", bio: "Synthetic visual preview only", is_license_verified: true, rating_average: 4.6, rating_count: 83, rating_score: 4.58, profile_picture_url: "", distance_km: 4.2, organizations: [{ id: 72, name: "Mediqo Demo Hospital", type: "HOSPITAL", city: "Hyderabad", state: "Telangana", address: "Jubilee Hills", postal_code: "500033", latitude: "17.4319", longitude: "78.4075" }] },
  { id: 9103, name: "Dr. Neha Rao", specialization: "Dermatology", qualification: "MBBS, DDVL", experience_years: 7, consultation_fee: "500.00", bio: "Synthetic visual preview only", is_license_verified: false, rating_average: null, rating_count: 0, rating_score: null, profile_picture_url: "", distance_km: null, organizations: [{ id: 73, name: "Mediqo Demo Clinic", type: "CLINIC", city: "Hyderabad", state: "Telangana", address: "Madhapur", postal_code: "500081", latitude: null, longitude: null }] },
];
const hospitals = [
  { id: 9201, name: "Mediqo Demo Hospital", type: "HOSPITAL", verification_status: "APPROVED", city: "Hyderabad", state: "Telangana", address: "Jubilee Hills, Hyderabad", postal_code: "500033", departments: ["Cardiology", "Emergency", "Internal Medicine"], doctor_count: 12, latitude: "17.4319", longitude: "78.4075", distance_km: 3.1 },
  { id: 9202, name: "Mediqo Demo Clinic", type: "CLINIC", verification_status: "APPROVED", city: "Hyderabad", state: "Telangana", address: "Banjara Hills, Hyderabad", postal_code: "500034", departments: ["Dermatology", "Family Medicine"], doctor_count: 4, latitude: "17.4126", longitude: "78.4482", distance_km: 5.8 },
];
const stories = [
  { id: 9301, title: "Community heart health screening", description: "A synthetic preview story for layout review. No real patient or provider details are used.", category: "HEALTH_AWARENESS", cover_image_url: "", organization_name: "Mediqo Demo Hospital", organization_city: "Hyderabad", published_at: "2026-11-18T05:30:00Z" },
  { id: 9302, title: "New outpatient services now available", description: "A synthetic preview story to validate card spacing, metadata, and responsive layout.", category: "NEW_FACILITY", cover_image_url: "", organization_name: "Mediqo Demo Clinic", organization_city: "Hyderabad", published_at: "2026-11-12T05:30:00Z" },
];
let responseMode = "populated";
const browser = await chromium.launch({ headless: true, executablePath });
const measurements = [];
const observedApiPaths = [];
try {
  for (const width of [360, 390, 768, 1024, 1440, 1920]) {
    for (const theme of ["light", "dark"]) {
      for (const kind of ["doctors", "hospitals", "stories"]) {
        const page = await browser.newPage({ viewport: { width, height: 900 }, reducedMotion: "reduce" });
        await page.addInitScript(value => localStorage.setItem("mediqo-theme", value), theme);
        await page.route("**/api/public/**", async route => {
          const url = new URL(route.request().url());
          const resource = url.pathname.split("/").filter(Boolean).at(-1);
          observedApiPaths.push(`${url.pathname}${url.search}`);
          if (resource === "next-available") return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ results: [] }) });
          if (responseMode === "error") return route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: "synthetic preview unavailable" }) });
          const records = resource === "doctors" ? doctors : resource === "hospitals" ? hospitals : stories;
          const filtered = responseMode === "empty" ? [] : records;
          return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ count: filtered.length, results: filtered, page: 1, page_size: 12, has_next: false, has_previous: false }) });
        });
        await page.goto(`${base}/${kind}`, { waitUntil: "domcontentloaded" });
        await page.locator(".public-result-count").waitFor({ state: "visible", timeout: 8000 });
        const dimensions = await page.evaluate(() => ({ viewport: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth }));
        if (dimensions.scroll > dimensions.viewport) throw new Error(`${kind} horizontal overflow at ${width}px ${theme}: ${JSON.stringify(dimensions)}`);
        if (responseMode === "populated" && !(await page.locator(".public-card").count())) throw new Error(`${kind} cards did not render at ${width}px ${theme}`);
        const file = `${kind}-${width}-${theme}.png`;
        await page.screenshot({ path: path.join(out, file), fullPage: true });
        measurements.push({ kind, width, theme, ...dimensions, resultCards: await page.locator(".public-card").count(), screenshot: file, syntheticData: true });
        if (width === 360 && theme === "light" && kind === "doctors") {
          const bar = page.locator(".public-filter");
          const before = await bar.boundingBox();
          await page.locator(".public-advanced-filters > summary").click();
          const after = await bar.boundingBox();
          if (before.y !== after.y || before.height !== after.height) throw new Error(`Opening filters resized or shifted the main search bar: ${JSON.stringify({ before, after })}`);
          await page.screenshot({ path: path.join(out, "doctors-360-light-filters-open.png"), fullPage: true });
          measurements.push({ kind: "filter-drawer", width, theme, searchBarStable: true, screenshot: "doctors-360-light-filters-open.png", syntheticData: true });
          await page.locator('select[name="min_rating"]').selectOption("4");
          await page.getByRole("button", { name: "Apply filters" }).click();
          await page.waitForFunction(() => new URLSearchParams(location.search).get("min_rating") === "4");
          if (!observedApiPaths.some(value => value.includes("/public/doctors/") && new URLSearchParams(value.split("?")[1]).get("min_rating") === "4")) {
            throw new Error("Applied rating filter was not sent to the public doctor API.");
          }
        }
        if (width === 390 && theme === "light" && kind === "doctors") {
          await page.getByRole("button", { name: "Top rated" }).click();
          await page.waitForFunction(() => new URLSearchParams(location.search).get("sort") === "top-rated");
          if (!observedApiPaths.some(value => value.includes("/public/doctors/") && new URLSearchParams(value.split("?")[1]).get("sort") === "top-rated")) {
            throw new Error("Top-rated sort was not sent to the public doctor API.");
          }
        }
        if (width === 390 && theme === "light" && kind === "stories") {
          await page.locator(".public-advanced-filters > summary").click();
          await page.locator('input[name="organization"]').fill("Mediqo Demo Hospital");
          await page.locator('select[name="category"]').selectOption("HEALTH_AWARENESS");
          await page.getByRole("button", { name: "Apply filters" }).click();
          await page.waitForFunction(() => {
            const query = new URLSearchParams(location.search);
            return query.get("organization") === "Mediqo Demo Hospital" && query.get("category") === "HEALTH_AWARENESS";
          });
          if (!observedApiPaths.some(value => value.includes("/public/stories/") && new URLSearchParams(value.split("?")[1]).get("organization") === "Mediqo Demo Hospital")) {
            throw new Error("Story organization filter was not sent to the public story API.");
          }
        }
        await page.close();
      }
    }
  }
  for (const mode of ["empty", "error"]) {
    responseMode = mode;
    const page = await browser.newPage({ viewport: { width: 390, height: 900 }, reducedMotion: "reduce" });
    await page.goto(`${base}/doctors`, { waitUntil: "domcontentloaded" });
    await page.locator(".public-status").waitFor({ state: "visible", timeout: 8000 });
    await page.screenshot({ path: path.join(out, `doctors-390-${mode}.png`), fullPage: true });
    measurements.push({ kind: mode, width: 390, theme: "light", screenshot: `doctors-390-${mode}.png`, syntheticData: true });
    await page.close();
  }
} finally {
  await browser.close();
}
writeFileSync(path.join(out, "results.json"), JSON.stringify({ preview: "local-only, synthetic API fixtures", observedApiPaths, measurements }, null, 2));
console.log(JSON.stringify({ out, checks: measurements.length, syntheticOnly: true }));
