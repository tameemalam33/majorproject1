import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const frontendUrl = process.env.MEDIQO_FRONTEND_URL ?? "http://127.0.0.1:5173";
const chromeExecutable = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
  ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const axePath = path.join(root, "frontend", "node_modules", "axe-core", "axe.min.js");
const reportDir = path.join(root, "reports", "phase-7", "browser", new Date().toISOString().replaceAll(":", "-").replaceAll(".", "-"), "role-ui");
mkdirSync(reportDir, { recursive: true });

const roles = [
  ["PATIENT", "patient"], ["DOCTOR", "doctor"], ["NURSE", "nurse"],
  ["RECEPTIONIST", "receptionist"], ["ORGANIZATION_ADMIN", "organization"], ["SUPER_ADMIN", "admin"],
];
const organizationRoles = new Set(["DOCTOR", "NURSE", "RECEPTIONIST", "ORGANIZATION_ADMIN"]);
const results = [];
const failures = [];
const browser = await chromium.launch({ headless: true, executablePath: chromeExecutable });

try {
  for (const [role, segment] of roles) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 960 } });
    const page = await context.newPage();
    const roleIndex = roles.findIndex(item => item[0] === role) + 1;
    const subject = `00000000-0000-4000-8000-${String(roleIndex).padStart(12, "0")}`;
    const email = `visual-${role.toLowerCase()}@example.invalid`;
    const now = Math.floor(Date.now() / 1000);
    const encode = value => Buffer.from(JSON.stringify(value)).toString("base64url");
    const accessToken = `${encode({ alg: "HS256", typ: "JWT" })}.${encode({
      sub: subject, email, aud: "authenticated", role: "authenticated", iat: now, exp: now + 3600,
    })}.synthetic-ui-signature`;
    const organization = organizationRoles.has(role) ? [{
      id: 42, name: "Synthetic visual organization", type: "CLINIC", city: "Example city", state: "Example state",
      role, verification_status: "APPROVED", is_active: true, departments: [],
    }] : [];

    await page.route("**/api/**", route => route.fulfill({
      status: 401,
      contentType: "application/json",
      body: JSON.stringify({ error: "Synthetic UI-only browser check" }),
    }));
    await page.route("**/api/profile/sync/", route => route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ id: roleIndex, supabase_uid: subject,
        email, full_name: `Synthetic ${role.replaceAll("_", " ")}`, role, platform_permissions: ["OWNER"], organizations: organization }),
    }));
    await page.route("**/auth/v1/token*", route => route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ access_token: accessToken, token_type: "bearer", expires_in: 3600,
        expires_at: now + 3600, refresh_token: `synthetic-refresh-${role.toLowerCase()}`,
        user: { id: subject, aud: "authenticated", role: "authenticated", email, email_confirmed_at: new Date().toISOString(),
          app_metadata: { provider: "email", providers: ["email"] }, user_metadata: { full_name: `Synthetic ${role}` },
          identities: [], created_at: new Date().toISOString() } }),
    }));
    await page.route("**/auth/v1/logout*", route => route.fulfill({
      status: 200, contentType: "application/json", body: JSON.stringify({}),
    }));

    await page.goto(new URL("/sign-in", frontendUrl).toString(), { waitUntil: "domcontentloaded" });
    await page.locator('form input[name="email"]').fill(email);
    await page.locator('form input[name="password"]').fill("synthetic-ui-password");
    await page.locator('form button[type="submit"]').click();
    await page.waitForURL(url => url.pathname.startsWith(`/workspace/${segment}`), { timeout: 15000 });
    if (organizationRoles.has(role)) {
      await page.goto(new URL(`/workspace/${segment}/overview?organization=42`, frontendUrl).toString(), { waitUntil: "domcontentloaded" });
      await page.waitForURL(url => url.pathname.startsWith(`/workspace/${segment}`) && url.searchParams.get("organization") === "42", { timeout: 5000 });
    }
    await page.getByRole("link", { name: "Visit website" }).waitFor({ state: "visible", timeout: 15000 });
    const brandLogoLoaded = await page.locator(".workspace-brand-mark").first().evaluate(image => image.complete && image.naturalWidth > 0);
    const initialWorkspace = new URL(page.url()).pathname + new URL(page.url()).search;
    await page.addScriptTag({ path: axePath });
    const axe = await page.evaluate(async () => {
      const report = await window.axe.run(document, {
        runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
      });
      return report.violations.map(item => ({ id: item.id, impact: item.impact, nodes: item.nodes.length,
        samples: item.nodes.slice(0, 8).map(node => ({ target: node.target, summary: node.failureSummary?.slice(0, 240) })) }));
    });
    await page.screenshot({ path: path.join(reportDir, `${role.toLowerCase()}-workspace.png`), fullPage: true });
    await page.locator(".workspace-account > summary").click();
    await page.getByRole("button", { name: "Use dark theme" }).click();
    const darkThemeToggled = await page.locator(".workspace[data-theme=dark]").count() === 1;
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.locator(".workspace[data-theme=dark]").waitFor({ state: "visible", timeout: 15000 });
    await page.getByRole("link", { name: "Visit website" }).waitFor({ state: "visible", timeout: 15000 });
    await page.waitForFunction(() => getComputedStyle(document.querySelector(".workspace")).getPropertyValue("--surface").trim().toLowerCase() === "#111c2e");
    await page.addScriptTag({ path: axePath });
    const darkAxe = await page.evaluate(async () => {
      const report = await window.axe.run(document, {
        runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
      });
      return report.violations.map(item => ({ id: item.id, impact: item.impact, nodes: item.nodes.length,
        samples: item.nodes.slice(0, 8).map(node => ({ target: node.target, summary: node.failureSummary?.slice(0, 240) })) }));
    });
    const computedTheme = await page.evaluate(() => {
      const root = document.querySelector(".workspace");
      const link = document.querySelector(".workspace-links a:not([aria-current])");
      const current = document.querySelector(".workspace-links a[aria-current]");
      return { theme: root?.getAttribute("data-theme"), action: getComputedStyle(root).getPropertyValue("--action").trim(),
        text: getComputedStyle(root).getPropertyValue("--text").trim(),
        textSecondary: getComputedStyle(root).getPropertyValue("--text-secondary").trim(),
        linkColor: link ? getComputedStyle(link).color : null,
        currentColor: current ? getComputedStyle(current).color : null,
        currentBackground: current ? getComputedStyle(current).backgroundColor : null };
    });
    await page.screenshot({ path: path.join(reportDir, `${role.toLowerCase()}-workspace-dark.png`), fullPage: true });

    const mobile = role === "PATIENT";
    if (mobile) await page.setViewportSize({ width: 390, height: 844 });
    await page.locator(".workspace-website-link").click();
    await page.waitForURL(url => url.pathname === "/", { timeout: 5000 });
    let openWorkspace;
    let profileMenuVisible;
    if (mobile) {
      await page.getByRole("button", { name: "Open navigation" }).click();
      const drawer = page.locator(".public-drawer[open]");
      openWorkspace = drawer.getByRole("link", { name: "Open workspace" });
      await drawer.locator(".public-account > summary").click();
      profileMenuVisible = await drawer.getByRole("link", { name: "Return to workspace" }).count() === 1;
      await page.screenshot({ path: path.join(reportDir, "patient-public-header-mobile.png"), fullPage: false });
    } else {
      openWorkspace = page.locator(".public-header").getByRole("link", { name: "Open workspace" });
      await page.locator(".public-header .public-account > summary").click();
      profileMenuVisible = await page.getByRole("link", { name: "Return to workspace" }).count() === 1;
      await page.screenshot({ path: path.join(reportDir, `${role.toLowerCase()}-public-header.png`), fullPage: false });
    }
    const openWorkspaceVisible = await openWorkspace.count() === 1;
    await openWorkspace.click();
    await page.waitForURL(url => url.pathname.startsWith(`/workspace/${segment}`), { timeout: 5000 });
    const returnedWorkspace = new URL(page.url()).pathname + new URL(page.url()).search;
    const workspaceRestored = returnedWorkspace === initialWorkspace;
    await page.locator(".workspace-website-link").click();
    await page.waitForURL(url => url.pathname === "/", { timeout: 5000 });
    if (mobile) {
      await page.getByRole("button", { name: "Open navigation" }).click();
      await page.locator(".public-drawer .public-account > summary").click();
      await page.locator(".public-drawer").getByRole("button", { name: "Log out" }).click();
    } else {
      await page.locator(".public-header .public-account > summary").click();
      await page.locator(".public-header").getByRole("button", { name: "Log out" }).click();
    }
    if (mobile) await page.getByRole("button", { name: "Open navigation" }).click();
    const guestHeader = mobile ? page.locator(".public-drawer") : page.locator(".public-header-desktop");
    await page.getByRole("link", { name: "Sign in", exact: true }).waitFor({ state: "visible", timeout: 5000 }).catch(() => {});
    await page.getByRole("link", { name: "Get started" }).waitFor({ state: "visible", timeout: 5000 }).catch(() => {});
    const guestSignInVisible = await guestHeader.getByRole("link", { name: "Sign in", exact: true }).isVisible();
    const guestGetStartedVisible = await guestHeader.getByRole("link", { name: "Get started" }).isVisible();

    const result = { role, workspace: initialWorkspace, brandLogoLoaded, openWorkspaceVisible, profileMenuVisible, returnedWorkspace,
      workspaceRestored, guestSignInVisible, guestGetStartedVisible, darkThemeToggled, computedTheme,
      axe: { light: axe, dark: darkAxe } };
    results.push(result);
    if (!openWorkspaceVisible) failures.push(`${role}: Open workspace is missing on the public header.`);
    if (!brandLogoLoaded) failures.push(`${role}: workspace brand logo did not load.`);
    if (!profileMenuVisible) failures.push(`${role}: authenticated profile menu did not open.`);
    if (!workspaceRestored) failures.push(`${role}: returning from public home lost its workspace/organization context.`);
    if (!guestSignInVisible || !guestGetStartedVisible) failures.push(`${role}: public header did not return to its anonymous actions after sign-out.`);
    if (!darkThemeToggled || computedTheme.theme !== "dark") failures.push(`${role}: dark theme did not apply to the workspace.`);
    if (axe.length) failures.push(`${role}: role workspace has ${axe.length} accessibility violation(s).`);
    if (darkAxe.length) failures.push(`${role}: dark workspace has ${darkAxe.length} accessibility violation(s).`);
    await context.close();
  }

  const report = { kind: "synthetic-ui-only; auth and profile-sync responses intercepted locally", generatedAt: new Date().toISOString(), results, failures };
  writeFileSync(path.join(reportDir, "results.json"), JSON.stringify(report, null, 2));
  process.stdout.write(`${JSON.stringify({ reportDir, roleCount: results.length, failures }, null, 2)}\n`);
  if (failures.length) process.exitCode = 1;
} finally {
  await browser.close();
}
