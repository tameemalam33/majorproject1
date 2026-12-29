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
    let storyRecord;
    let conflictOnce = false;
    let doctorPhotoProfile = role === "DOCTOR" ? {
      id: 73, full_name: "Synthetic Doctor", email, phone_number: "", qualification: "MBBS", license_number: "SYN-73",
      experience_years: 4, is_verified: true, specialization: "General practice", consultation_fee: "300.00", bio: "Synthetic profile preview.",
      profile_picture_url: `https://synthetic-project.supabase.co/storage/v1/object/public/profile-photos/${subject}/old.webp`,
    } : undefined;
    let photoUploads = 0;
    let photoRemovals = 0;

    await page.route("**/api/**", async route => {
      const requestUrl = route.request().url();
      const method = route.request().method();
      if (role === "ORGANIZATION_ADMIN" && requestUrl.includes("/api/organization/42/stories/")) {
        if (method === "GET" && new URL(requestUrl).pathname === "/api/organization/42/stories/") {
          return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ count: storyRecord ? 1 : 0, stories: storyRecord ? [storyRecord] : [] }) });
        }
        if (method === "POST") {
          storyRecord = { id: 81, organization: 42, title: "Synthetic story draft", description: "Synthetic draft body", category: "HEALTH_AWARENESS",
            cover_image_url: "", status: "DRAFT", patient_consent_confirmed: false, author_name: "Synthetic administrator",
            published_at: null, expires_at: null, moderation_notes: "", moderated_by: null, updated_at: new Date().toISOString() };
          conflictOnce = true;
          return route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ message: "Draft created.", story: storyRecord }) });
        }
        if (method === "PATCH" && storyRecord) {
          if (conflictOnce) {
            conflictOnce = false;
            storyRecord = { ...storyRecord, title: "Concurrent server version", updated_at: new Date(Date.now() + 1000).toISOString() };
            return route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ error: "The story changed. Reload it before making changes." }) });
          }
          return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ message: "Story updated.", story: storyRecord }) });
        }
        if (method === "GET" && storyRecord) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ story: storyRecord }) });
      }
      if (role === "DOCTOR" && new URL(requestUrl).pathname === "/api/doctor/profile/photo/") {
        if (method === "POST") {
          photoUploads++;
          doctorPhotoProfile = { ...doctorPhotoProfile,
            profile_picture_url: `https://synthetic-project.supabase.co/storage/v1/object/public/profile-photos/${subject}/new-${photoUploads}.webp` };
        }
        if (method === "DELETE") {
          photoRemovals++;
          doctorPhotoProfile = { ...doctorPhotoProfile, profile_picture_url: "" };
        }
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
          profile: { profile_picture_url: doctorPhotoProfile.profile_picture_url }, cleanup_pending: false,
        }) });
      }
      if (role === "DOCTOR" && new URL(requestUrl).pathname === "/api/doctor/profile/") {
        if (method === "GET") return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(doctorPhotoProfile) });
        if (method === "PATCH") {
          doctorPhotoProfile = { ...doctorPhotoProfile, ...route.request().postDataJSON() };
          return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ profile: doctorPhotoProfile }) });
        }
      }
      return route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: "Synthetic UI-only browser check" }) });
    });
    if (role === "DOCTOR") {
      await page.route("**/auth/v1/user*", route => route.fulfill({ status: 200, contentType: "application/json",
        body: JSON.stringify({ id: subject, email }) }));
      await page.route("https://synthetic-project.supabase.co/storage/v1/object/**", async route => {
        if (route.request().method() === "POST") photoUploads++;
        if (route.request().method() === "DELETE") photoRemovals++;
        if (route.request().method() === "GET") return route.fulfill({ status: 200, contentType: "image/png",
          body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/ZL8AAAAASUVORK5CYII=", "base64") });
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(route.request().method() === "DELETE" ? [] : { Key: "synthetic" }) });
      });
    }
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
    let storyFlow;
    if (role === "ORGANIZATION_ADMIN") {
      await page.goto(new URL("/workspace/organization/stories?organization=42", frontendUrl).toString(), { waitUntil: "domcontentloaded" });
      await page.getByRole("button", { name: /New story/ }).click();
      await page.getByLabel("Title").fill("Autosaved synthetic draft");
      const unsavedDialog = page.waitForEvent("dialog").then(dialog => dialog.dismiss());
      await page.evaluate(() => window.history.back());
      await unsavedDialog;
      const stayedInEditor = new URL(page.url()).pathname.endsWith("/stories") && await page.getByText("Live draft preview").count() === 1;
      await page.getByLabel("Story content").fill("Synthetic story content used only by this browser test.");
      const createdRequest = page.waitForRequest(request => request.url().includes("/api/organization/42/stories/") && request.method() === "POST");
      await createdRequest;
      await page.getByText("Draft saved.", { exact: true }).waitFor({ timeout: 10000 });
      const livePreview = await page.locator(".story-preview-card h3").textContent();
      await page.getByLabel("Title").fill("Local conflicting edit");
      await page.getByRole("button", { name: "Load latest version" }).waitFor({ timeout: 10000 });
      await page.getByRole("button", { name: "Load latest version" }).click();
      await page.locator(".story-preview-card h3").getByText("Concurrent server version", { exact: true }).waitFor({ timeout: 5000 });
      storyFlow = { saved: !!storyRecord?.id, livePreview, conflictRecovered: true, navigationGuard: stayedInEditor };
      await page.setViewportSize({ width: 390, height: 844 });
      await page.screenshot({ path: path.join(reportDir, "organization-story-editor-mobile.png"), fullPage: true });
      await page.getByRole("button", { name: "Close", exact: true }).click();
      await page.setViewportSize({ width: 1440, height: 960 });
    }
    let photoFlow;
    if (role === "DOCTOR") {
      await page.goto(new URL("/workspace/doctor/profile?organization=42", frontendUrl).toString(), { waitUntil: "domcontentloaded" });
      await page.getByLabel("Professional photo").setInputFiles({ name: "doctor.png", mimeType: "image/png",
        buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/ZL8AAAAASUVORK5CYII=", "base64") });
      await page.getByRole("button", { name: "Upload and replace photo" }).click();
      await page.getByText("Profile photo updated.", { exact: true }).waitFor({ timeout: 10000 });
      await page.getByLabel("Professional photo").setInputFiles({ name: "replacement.png", mimeType: "image/png",
        buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/ZL8AAAAASUVORK5CYII=", "base64") });
      await page.getByRole("button", { name: "Upload and replace photo" }).click();
      await page.getByText("Profile photo updated.", { exact: true }).waitFor({ timeout: 10000 });
      await page.getByRole("button", { name: "Remove photo" }).click();
      await page.getByText("Profile photo removed.", { exact: true }).waitFor({ timeout: 10000 });
      photoFlow = { uploads: photoUploads, removals: photoRemovals, replaced: photoUploads === 2,
        removedFromProfile: doctorPhotoProfile?.profile_picture_url === "" };
      await page.setViewportSize({ width: 390, height: 844 });
      await page.screenshot({ path: path.join(reportDir, "doctor-photo-profile-mobile.png"), fullPage: true });
      await page.setViewportSize({ width: 1440, height: 960 });
    }
    await page.getByRole("link", { name: "Visit Mediqo website" }).waitFor({ state: "visible", timeout: 15000 });
    const brandLogoLoaded = await page.locator(".workspace-brand-mark").first().evaluate(image => image.complete && image.naturalWidth > 0);
    let networkFlow;
    if (role === "PATIENT") {
      await page.evaluate(() => window.dispatchEvent(new Event("offline")));
      await page.getByText("You are offline. Changes are not being sent; reconnect and retry.").waitFor();
      await page.evaluate(() => window.dispatchEvent(new Event("online")));
      await page.getByText("Connection restored. Retry any action that did not finish.").waitFor();
      networkFlow = { offlineNotice: true, recoveryNotice: true };
    }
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
    await page.getByRole("link", { name: "Visit Mediqo website" }).waitFor({ state: "visible", timeout: 15000 });
    await page.waitForFunction(() => getComputedStyle(document.querySelector(".workspace")).getPropertyValue("--surface").trim().toLowerCase() === "#111c2e");
    await page.addScriptTag({ path: axePath });
    const darkAxe = await page.evaluate(async () => {
      const report = await window.axe.run(document, {
        runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
      });
      return report.violations.map(item => ({ id: item.id, impact: item.impact, nodes: item.nodes.length,
        samples: item.nodes.slice(0, 8).map(node => ({ target: node.target, summary: node.failureSummary?.slice(0, 240) })) }));
    });
    const responsiveChecks = [];
    for (const width of [390, 768, 1440]) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 960 });
      const lightLayout = await page.evaluate(() => ({ viewport: document.documentElement.clientWidth,
        document: document.documentElement.scrollWidth }));
      const lightResponsiveAxe = await page.evaluate(async () => (await window.axe.run(document, {
        runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
      })).violations.map(item => ({ id: item.id, impact: item.impact, nodes: item.nodes.map(node => ({ target: node.target, summary: node.failureSummary?.slice(0, 240) })) })));
      responsiveChecks.push({ width, theme: "light", horizontalOverflow: lightLayout.document > lightLayout.viewport,
        accessibilityViolations: lightResponsiveAxe });
      if (lightLayout.document > lightLayout.viewport) failures.push(`${role}: horizontal overflow at ${width}px in light theme.`);
      if (lightResponsiveAxe.length) failures.push(`${role}: ${lightResponsiveAxe.length} accessibility violation(s) at ${width}px in light theme.`);
    }
    await page.setViewportSize({ width: 1440, height: 960 });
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
    for (const width of [390, 768, 1440]) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 960 });
      const darkLayout = await page.evaluate(() => ({ viewport: document.documentElement.clientWidth,
        document: document.documentElement.scrollWidth }));
      const darkResponsiveAxe = await page.evaluate(async () => (await window.axe.run(document, {
        runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
      })).violations.map(item => ({ id: item.id, impact: item.impact, nodes: item.nodes.map(node => ({ target: node.target, summary: node.failureSummary?.slice(0, 240) })) })));
      responsiveChecks.push({ width, theme: "dark", horizontalOverflow: darkLayout.document > darkLayout.viewport,
        accessibilityViolations: darkResponsiveAxe });
      if (darkLayout.document > darkLayout.viewport) failures.push(`${role}: horizontal overflow at ${width}px in dark theme.`);
      if (darkResponsiveAxe.length) failures.push(`${role}: ${darkResponsiveAxe.length} accessibility violation(s) at ${width}px in dark theme.`);
    }
    await page.setViewportSize({ width: 1440, height: 960 });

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

    const result = { role, workspace: initialWorkspace, brandLogoLoaded, openWorkspaceVisible, profileMenuVisible, returnedWorkspace, storyFlow, photoFlow, networkFlow, responsiveChecks,
      workspaceRestored, guestSignInVisible, guestGetStartedVisible, darkThemeToggled, computedTheme,
      axe: { light: axe, dark: darkAxe } };
    results.push(result);
    if (!openWorkspaceVisible) failures.push(`${role}: Open workspace is missing on the public header.`);
    if (!brandLogoLoaded) failures.push(`${role}: workspace brand logo did not load.`);
    if (!profileMenuVisible) failures.push(`${role}: authenticated profile menu did not open.`);
    if (!workspaceRestored) failures.push(`${role}: returning from public home lost its workspace/organization context.`);
    if (!guestSignInVisible || !guestGetStartedVisible) failures.push(`${role}: public header did not return to its anonymous actions after sign-out.`);
    if (!darkThemeToggled || computedTheme.theme !== "dark") failures.push(`${role}: dark theme did not apply to the workspace.`);
    if (role === "ORGANIZATION_ADMIN" && (!storyFlow?.saved || !storyFlow.conflictRecovered || !storyFlow.navigationGuard || !storyFlow.livePreview?.includes("Autosaved"))) {
      failures.push("ORGANIZATION_ADMIN: story autosave, live preview, version recovery or unsaved navigation guard failed.");
    }
    if (role === "DOCTOR" && (!photoFlow?.removedFromProfile || !photoFlow.replaced || photoFlow.removals !== 1)) {
      failures.push("DOCTOR: profile photo upload, replacement cleanup or removal failed.");
    }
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
