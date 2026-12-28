import { chromium } from "playwright";

const origin = process.env.MEDIQO_FRONTEND_URL ?? "http://127.0.0.1:5173";
const email = process.env.MEDIQO_AUTH_TEST_EMAIL;
const password = process.env.MEDIQO_AUTH_TEST_PASSWORD;
const chromeExecutable = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
  ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

if (!email || !password) {
  throw new Error("Secure local credential prompt did not provide a test account.");
}

const result = {
  auth: { endpoint: null, status: null, code: null, tokenIssued: false },
  profileSync: { endpoint: null, status: null, role: null },
  dashboard: { path: null, reached: false },
};
const responseTasks = [];
const browser = await chromium.launch({ headless: true, executablePath: chromeExecutable });

try {
  const context = await browser.newContext();
  const page = await context.newPage();
  page.on("response", response => {
    responseTasks.push((async () => {
    const url = new URL(response.url());
    if (url.pathname.endsWith("/auth/v1/token") && url.searchParams.get("grant_type") === "password") {
      result.auth.endpoint = url.pathname;
      result.auth.status = response.status();
      try {
        const payload = await response.json();
        result.auth.tokenIssued = typeof payload.access_token === "string" && payload.access_token.length > 0;
        const rawCode = typeof payload.code === "string" ? payload.code : "";
        if (/^[a-z0-9_-]{1,64}$/i.test(rawCode)) result.auth.code = rawCode;
      } catch {
        result.auth.code = "unreadable_response";
      }
    }
    if (url.pathname.endsWith("/api/profile/sync/")) {
      result.profileSync.endpoint = url.pathname;
      result.profileSync.status = response.status();
      if (response.ok()) {
        try {
          const payload = await response.json();
          if (typeof payload.role === "string" && /^[A-Z_]{2,32}$/.test(payload.role)) {
            result.profileSync.role = payload.role;
          }
        } catch {
          result.profileSync.role = null;
        }
      }
    }
    })());
  });

  await page.goto(new URL("/sign-in", origin).toString(), { waitUntil: "domcontentloaded" });
  await page.locator('form input[name="email"]').fill(email);
  await page.locator('form input[name="password"]').fill(password);
  await page.locator('form button[type="submit"]').click();

  await page.waitForFunction(() =>
    window.location.pathname.startsWith("/workspace/")
      || Boolean(document.querySelector('[role="alert"]')),
  null, { timeout: 30000 }).catch(() => undefined);
  await Promise.all(responseTasks);
  result.dashboard.path = new URL(page.url()).pathname;
  result.dashboard.reached = result.dashboard.path.startsWith("/workspace/")
    && result.profileSync.status === 200
    && result.profileSync.role !== null;
  await context.close();
} finally {
  await browser.close();
}

process.stdout.write(`${JSON.stringify(result)}\n`);
