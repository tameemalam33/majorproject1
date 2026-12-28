import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const frontendUrl = process.env.MEDIQO_FRONTEND_URL ?? "http://127.0.0.1:5173";
const chromeExecutable = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
  ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const currentDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(currentDir, "..", "..");
const reportDir = path.join(repoRoot, "reports", "phase-7", "browser", new Date().toISOString().replaceAll(":", "-").replaceAll(".", "-"));
const axePath = path.join(repoRoot, "frontend", "node_modules", "axe-core", "axe.min.js");
mkdirSync(reportDir, { recursive: true });

const browser = await chromium.launch({ headless: true, executablePath: chromeExecutable });
const errors = { console: 0, page: 0, requestFailed: [], serverResponses: [] };
const results = [];
const failedChecks = [];
const routes = [
  { name: "landing", path: "/", heading: /healthcare|care/i },
  { name: "signin", path: "/sign-in", heading: /sign in/i },
  { name: "signup", path: "/sign-in?mode=signup", heading: /create a patient account/i },
  { name: "hospitals", path: "/hospitals", heading: /hospitals/i },
  { name: "doctors", path: "/doctors", heading: /find a doctor/i },
  { name: "home-care", path: "/home-care", heading: /home care/i },
];

try {
  for (const viewportWidth of [360, 390, 768, 1024, 1440]) {
    const context = await browser.newContext({ viewport: { width: viewportWidth, height: 900 }, reducedMotion: "reduce" });
    const page = await context.newPage();
    await page.route("**/api/**", route => route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ count: 0, results: [], services: [], has_more: false }),
    }));
    page.on("console", message => { if (message.type() === "error") errors.console += 1; });
    page.on("pageerror", () => { errors.page += 1; });
    page.on("response", response => {
      if (response.status() >= 500) errors.serverResponses.push({ path: new URL(response.url()).pathname, status: response.status() });
    });
    page.on("requestfailed", request => {
      const errorText = request.failure()?.errorText ?? "request_failed";
      if (errorText !== "net::ERR_ABORTED") errors.requestFailed.push({
        path: new URL(request.url()).pathname,
        error: errorText.replace(/[^A-Za-z0-9_.:-]/g, "").slice(0, 64),
      });
    });

    for (const route of routes) {
      const response = await page.goto(new URL(route.path, frontendUrl).toString(), { waitUntil: "domcontentloaded" });
      await page.locator("body").waitFor();
      await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => undefined);
      await page.waitForTimeout(250);
      await page.locator("h1").first().waitFor({ state: "visible", timeout: 10000 }).catch(() => undefined);
      const headingTexts = await page.locator("h1, h2").allInnerTexts();
      const headingFound = headingTexts.some(text => route.heading.test(text.replace(/\s+/g, " ")));
      const brand = page.locator(".public-brand-mark").first();
      const brandLogoLoaded = await brand.count() > 0 && await brand.evaluate(image => image.complete && image.naturalWidth > 0);
      const heroImageCount = route.path === "/" ? await page.locator(".public-hero img:not(.preview-mark)").count() : 0;
      const primaryNavLabels = route.path === "/" ? await page.locator(".public-header .public-nav a").allInnerTexts() : [];
      const footerGroups = route.path === "/" ? await page.locator(".public-footer-grid h2").allInnerTexts() : [];
      const dimensions = await page.evaluate(() => ({
        viewport: document.documentElement.clientWidth,
        document: document.documentElement.scrollWidth,
      }));
      const navigationTiming = await page.evaluate(() => {
        const entry = performance.getEntriesByType("navigation")[0];
        return entry ? { responseEndMs: Math.round(entry.responseEnd), domContentLoadedMs: Math.round(entry.domContentLoadedEventEnd) } : null;
      });
      const axe = await page.addScriptTag({ path: axePath }).then(() => page.evaluate(async () => {
        const report = await window.axe.run(document, {
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
        });
        return {
          violations: report.violations.map(item => ({
            id: item.id,
            impact: item.impact,
            help: item.help,
            nodes: item.nodes.length,
            targets: item.nodes.slice(0, 8).map(node => node.target),
          })),
          passes: report.passes.length,
          incomplete: report.incomplete.length,
        };
      }));

      const screenshot = `${route.name}-${viewportWidth}.png`;
      await page.screenshot({ path: path.join(reportDir, screenshot), fullPage: true });
      const result = {
        route: route.name,
        path: route.path,
        viewport: viewportWidth,
        status: response?.status() ?? null,
        headingFound,
        brandLogoLoaded,
        heroImageCount,
        primaryNavLabels,
        footerGroups,
        primaryHeading: headingTexts[0]?.replace(/\s+/g, " ") ?? null,
        horizontalOverflow: dimensions.document > dimensions.viewport,
        navigationTiming,
        screenshot,
        axe,
      };
      results.push(result);
      if (result.status !== 200) failedChecks.push(`${route.path}: HTTP ${result.status} at ${viewportWidth}px`);
      if (!headingFound) failedChecks.push(`${route.path}: expected heading missing at ${viewportWidth}px`);
      if (!brandLogoLoaded) failedChecks.push(`${route.path}: brand logo did not load at ${viewportWidth}px.`);
      if (route.path === "/" && heroImageCount !== 0) failedChecks.push(`Homepage still contains ${heroImageCount} hero image(s) at ${viewportWidth}px.`);
      if (route.path === "/" && !primaryNavLabels.includes("Home")) failedChecks.push(`Homepage navigation missing at ${viewportWidth}px.`);
      if (route.path === "/" && !footerGroups.includes("Resources and legal")) failedChecks.push(`Homepage footer links missing at ${viewportWidth}px.`);
      if (axe.violations.length > 0) failedChecks.push(`${route.path}: ${axe.violations.length} accessibility violation(s) at ${viewportWidth}px`);
    }

    if (viewportWidth === 390) {
      await page.goto(new URL("/", frontendUrl).toString(), { waitUntil: "domcontentloaded" });
      await page.getByRole("button", { name: "Open navigation" }).click();
      const drawerOpen = await page.locator(".public-drawer[open]").count();
      if (drawerOpen !== 1) failedChecks.push("Mobile public navigation did not open.");
      await page.getByRole("link", { name: "Find doctors" }).last().click();
      if (new URL(page.url()).pathname !== "/doctors") failedChecks.push("Mobile public navigation did not open the doctor directory.");
      await page.goBack();
      if (new URL(page.url()).pathname !== "/") failedChecks.push("Browser Back did not return to the public homepage.");
      await page.goForward();
      if (new URL(page.url()).pathname !== "/doctors") failedChecks.push("Browser Forward did not restore the doctor directory.");
      results.push({ route: "mobile-public-navigation-history", viewport: viewportWidth,
        status: drawerOpen === 1 ? "passed" : "failed", drawerOpen: drawerOpen === 1 });

      await page.goto(new URL("/sign-in?mode=signup", frontendUrl).toString(), { waitUntil: "domcontentloaded" });
      await page.getByLabel("Full name").fill("Synthetic Browser Check");
      await page.getByLabel("Phone number").fill("1");
      await page.getByLabel("Email address").fill("synthetic@example.invalid");
      const passwords = page.locator("input[type=password]");
      await passwords.nth(0).fill("not-a-real-password");
      await passwords.nth(1).fill("not-a-real-password");
      await page.getByRole("button", { name: "Create account" }).click();
      const validationMessage = await page.getByRole("alert").innerText();
      if (!/phone number/i.test(validationMessage)) failedChecks.push("Signup client-side phone validation did not appear.");
      results.push({ route: "signup-client-validation", viewport: viewportWidth, status: "passed", externalRequestSent: false });
    }
    if (viewportWidth === 1440) {
      await page.goto(new URL("/", frontendUrl).toString(), { waitUntil: "domcontentloaded" });
      await page.getByRole("button", { name: "Use dark theme" }).click();
      const darkThemeApplied = await page.locator(".public-site[data-theme=dark]").count() === 1;
      if (!darkThemeApplied) failedChecks.push("Dark theme did not apply to the public homepage.");
      await page.addScriptTag({ path: axePath });
      const darkAxe = await page.evaluate(async () => {
        const report = await window.axe.run(document, {
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
        });
        return report.violations.map(item => ({ id: item.id, impact: item.impact, nodes: item.nodes.length }));
      });
      if (darkAxe.length) failedChecks.push(`Dark homepage has ${darkAxe.length} accessibility violation(s).`);
      await page.screenshot({ path: path.join(reportDir, "landing-dark-1440.png"), fullPage: true });
      results.push({ route: "landing-dark", viewport: viewportWidth, status: darkThemeApplied ? "passed" : "failed",
        screenshot: "landing-dark-1440.png", darkThemeApplied, axe: { violations: darkAxe } });
    }
    await context.close();
  }

  const report = { generatedAt: new Date().toISOString(), frontendUrl, results, errors, failedChecks };
  if (errors.serverResponses.length > 0) failedChecks.push(`${errors.serverResponses.length} API response(s) returned HTTP 5xx.`);
  if (errors.page > 0) failedChecks.push(`${errors.page} uncaught page exception(s) occurred.`);
  if (errors.requestFailed.length > 0) failedChecks.push(`${errors.requestFailed.length} browser request(s) failed.`);
  writeFileSync(path.join(reportDir, "results.json"), JSON.stringify(report, null, 2));
  console.log(JSON.stringify({ reportDir, screenCount: results.filter(result => result.screenshot).length,
    accessibilityViolationCount: results.reduce((count, result) => count + (result.axe?.violations.length ?? 0), 0),
    horizontalOverflowCount: results.filter(result => result.horizontalOverflow).length, errors, failedChecks }, null, 2));
  if (failedChecks.length > 0) process.exitCode = 1;
} finally {
  await browser.close();
}
