import { spawn, execFileSync } from "node:child_process";
import http from "node:http";
import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const BACKEND_PORT = 8010;
const NEXT_INTERNAL_PORT = 3011;
const FRONTEND_PORT = 3010;
const TEST_DB = "codeatlas_test";
const BASE_URL = `http://localhost:${FRONTEND_PORT}`;
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`;
const SCREENSHOT_DIR =
  "/home/shubham/.gemini/antigravity/brain/140f8367-614c-4aff-ae36-de726e9c31e8/screenshots";

function runSql(sql) {
  return execFileSync(
    "psql",
    [
      "-h",
      "localhost",
      "-p",
      "5432",
      "-U",
      "codeatlas",
      "-d",
      TEST_DB,
      "-t",
      "-A",
      "-c",
      sql,
    ],
    {
      env: { ...process.env, PGPASSWORD: "codeatlas" },
      encoding: "utf8",
    },
  ).trim();
}

async function waitForUrl(url, timeoutMs = 20000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok || res.status === 401 || res.status === 404) {
        return;
      }
    } catch {
      // Retry
    }
    await new Promise((r) => setTimeout(r, 400));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function main() {
  console.log("=== CodeAtlas Task 4P.6: Account Settings E2E Verification ===");
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

  runSql(
    "DELETE FROM consumed_security_tokens; DELETE FROM user_identities; DELETE FROM refresh_tokens; DELETE FROM repositories; DELETE FROM users;",
  );

  const backendProc = spawn(
    "/home/shubham/projects/codeatlas/backend/.venv/bin/python",
    [
      "-m",
      "uvicorn",
      "app.main:app",
      "--host",
      "127.0.0.1",
      "--port",
      String(BACKEND_PORT),
    ],
    {
      cwd: "/home/shubham/projects/codeatlas/backend",
      env: {
        ...process.env,
        DATABASE_URL: `postgresql+asyncpg://codeatlas:codeatlas@localhost:5432/${TEST_DB}`,
        FRONTEND_ORIGIN: BASE_URL,
        ENVIRONMENT: "testing",
      },
      stdio: "pipe",
    },
  );
  backendProc.stdout.on("data", (d) => console.log("[Backend]", d.toString().trim()));
  backendProc.stderr.on("data", (d) => console.error("[Backend]", d.toString().trim()));

  const frontendProc = spawn(
    "npx",
    ["next", "start", "-p", String(NEXT_INTERNAL_PORT)],
    {
      cwd: "/home/shubham/projects/codeatlas/frontend",
      env: { ...process.env },
      stdio: "pipe",
    },
  );

  // Isolated same-origin reverse proxy on FRONTEND_PORT so /api/backend/* hits BACKEND_PORT (codeatlas_test)
  // regardless of any user dev server on 3000/8000.
  const proxyServer = http.createServer((req, res) => {
    const reqUrl = req.url || "/";
    const isApi = reqUrl.startsWith("/api/backend/");
    const targetPort = isApi ? BACKEND_PORT : NEXT_INTERNAL_PORT;
    const targetPath = isApi ? reqUrl.replace(/^\/api\/backend/, "") : reqUrl;

    const proxyReq = http.request(
      {
        hostname: "127.0.0.1",
        port: targetPort,
        path: targetPath,
        method: req.method,
        headers: req.headers,
      },
      (proxyRes) => {
        res.writeHead(proxyRes.statusCode || 500, proxyRes.headers);
        proxyRes.pipe(res, { end: true });
      },
    );
    proxyReq.on("error", (err) => {
      res.writeHead(502, { "Content-Type": "text/plain" });
      res.end(String(err));
    });
    req.pipe(proxyReq, { end: true });
  });
  await new Promise((resolve) => proxyServer.listen(FRONTEND_PORT, "127.0.0.1", resolve));

  frontendProc.stderr.on("data", (data) => {
    const msg = data.toString().trim();
    if (msg) console.error("[Frontend]", msg);
  });

  const cleanup = () => {
    try {
      proxyServer.closeAllConnections?.();
      proxyServer.close();
    } catch {}
    try {
      backendProc.kill("SIGKILL");
    } catch {}
    try {
      frontendProc.kill("SIGKILL");
    } catch {}
  };
  process.on("exit", cleanup);
  process.on("SIGINT", () => {
    cleanup();
    process.exit(1);
  });
  process.on("SIGTERM", () => {
    cleanup();
    process.exit(1);
  });

  let browser;
  try {
    await waitForUrl(`${BACKEND_URL}/health`, 20000);
    await waitForUrl(`${BASE_URL}/login`, 20000);

    browser = await chromium.launch({ headless: true });

    // ------------------------------------------------------------------
    // Scenario H & I & J: Real Backend Registration, Settings Nav,
    // Profile Update, Password Change, Reauth + Linking Initiation
    // ------------------------------------------------------------------
    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
    });
    const page = await context.newPage();

    const uniqueEmail = `settings-e2e-${Date.now()}@example.com`;
    const initialPassword = "InitialPassword123!";
    const updatedPassword = "UpdatedPassword456!";

    await page.goto(`${BASE_URL}/register`, { waitUntil: "networkidle" });
    await page.waitForSelector("#register-name");
    await page.fill("#register-name", "Initial Dev");
    await page.fill("#register-email", uniqueEmail);
    await page.fill("#register-password", initialPassword);
    await page.fill("#register-confirm-password", initialPassword);
    await page.click('button[type="submit"]');
    await page.waitForURL(`${BASE_URL}/`, { timeout: 15000 });

    // Open Account Settings via SidebarNav
    await page.click('button[aria-label="Account Settings"]');
    await page.waitForSelector("h1:has-text('Account Settings')", {
      timeout: 10000,
    });
    assert.ok(
      page.url().includes("section=settings"),
      "URL should reflect ?section=settings",
    );

    // Scenario H: Profile update + reload persistence
    const displayNameInput = page.locator("#account-display-name");
    await displayNameInput.fill("Updated Dev Name");
    await page.click('button:has-text("Save changes")');
    await page.waitForSelector("text=Display name updated.", { timeout: 10000 });

    await page.reload({ waitUntil: "networkidle" });
    await page.waitForSelector("h1:has-text('Account Settings')", {
      timeout: 10000,
    });
    const persistedName = await page.inputValue("#account-display-name");
    assert.strictEqual(persistedName, "Updated Dev Name");
    const dbDisplayName = runSql(
      `SELECT display_name FROM users WHERE email = '${uniqueEmail}';`,
    );
    assert.strictEqual(dbDisplayName, "Updated Dev Name");

    // Capture Desktop Light & Dark screenshots of Account Settings
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "account-settings-desktop-light.png"),
      fullPage: true,
    });
    const overflowDesktop = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    assert.strictEqual(overflowDesktop, false, "No desktop horizontal overflow");

    await page.click('button:has-text("Dark")');
    await page.waitForTimeout(200);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "account-settings-desktop-dark.png"),
      fullPage: true,
    });

    // Scenario I: Password Change (invalid current password -> valid change -> sign in with new password)
    await page.click('button:has-text("Change password")');
    await page.waitForSelector("#password-dialog-title", { timeout: 5000 });
    await page.fill("#current-password-input", "WrongPassword999!");
    await page.fill("#new-password-input", updatedPassword);
    await page.fill("#confirm-password-input", updatedPassword);
    await page.click('button:has-text("Update password")');
    await page.waitForSelector('[role="dialog"] [role="alert"]', {
      timeout: 10000,
    });

    await page.fill("#current-password-input", initialPassword);
    await page.click('button:has-text("Update password")');
    await page.waitForSelector(
      "text=Password updated and other active sessions revoked.",
      { timeout: 10000 },
    );

    // Scenario J: Reauthenticate with new password & initiate Google linking
    let capturedGoogleAuthUrl = null;
    await page.route("https://accounts.google.com/**", async (route) => {
      capturedGoogleAuthUrl = route.request().url();
      await route.fulfill({ status: 200, body: "Mock Google OAuth Page" });
    });

    await page.click('button:has-text("Connect Google")');
    await page.waitForSelector("#reauth-dialog-title", { timeout: 5000 });
    await page.fill("#reauth-password-input", updatedPassword);
    await page.click('button:has-text("Verify with password")');
    await page.waitForTimeout(1500);
    assert.ok(
      capturedGoogleAuthUrl &&
        capturedGoogleAuthUrl.startsWith("https://accounts.google.com/"),
      "Password reauth should authorize real backend link/start redirect to Google",
    );

    // Return to settings with link_status error banner & verify cleanup
    await page.goto(
      `${BASE_URL}/?section=settings&link_status=error&provider=google&message=This%20Google%20account%20is%20already%20linked.`,
      { waitUntil: "networkidle" },
    );
    await page.waitForSelector(
      "text=This Google account is already linked.",
      { timeout: 10000 },
    );
    assert.strictEqual(
      page.url().includes("link_status="),
      false,
      "Processed link_status query parameter should be cleaned",
    );

    // ------------------------------------------------------------------
    // Scenario K: Controlled Browser Tests for GitHub-Only MVP Restrictions
    // & Google-Only Set-Password OAuth Handoff Resume
    // ------------------------------------------------------------------
    const mockContext = await browser.newContext({
      viewport: { width: 390, height: 844 },
    });
    const mockPage = await mockContext.newPage();

    // Seed an authenticated session using the real user, then mock /account/identities for UI states
    await mockPage.goto(`${BASE_URL}/login`, { waitUntil: "networkidle" });
    await mockPage.waitForSelector("#login-email");
    await mockPage.fill("#login-email", uniqueEmail);
    await mockPage.fill("#login-password", updatedPassword);
    await mockPage.click('button[type="submit"]');
    await mockPage.waitForURL(`${BASE_URL}/`, { timeout: 15000 });

    // Mobile screenshot of Account Settings
    await mockPage.goto(`${BASE_URL}/?section=settings`, {
      waitUntil: "networkidle",
    });
    await mockPage.waitForSelector("h1:has-text('Account Settings')", {
      timeout: 10000,
    });
    const overflowMobile = await mockPage.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    assert.strictEqual(overflowMobile, false, "No mobile horizontal overflow");
    await mockPage.screenshot({
      path: path.join(SCREENSHOT_DIR, "account-settings-mobile-light.png"),
      fullPage: true,
    });

    // GitHub-only restriction state
    await mockPage.route("**/api/v1/account/identities", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          has_password: false,
          usable_auth_methods_count: 1,
          identities: [
            {
              provider: "github",
              provider_email: "octocat@example.com",
              is_email_verified: true,
              created_at: "2026-01-01T00:00:00Z",
            },
          ],
        }),
      });
    });
    await mockPage.click('button:has-text("Refresh")');
    await mockPage.waitForSelector(
      "text=Setting a password is not available for GitHub-only accounts in this version",
      { timeout: 10000 },
    );
    const setPwDisabled = await mockPage
      .locator('button:has-text("Set password")')
      .isDisabled();
    assert.strictEqual(setPwDisabled, true, "GitHub-only Set password disabled");

    // Google-only OAuth reauth handoff resume -> Set Password Dialog opens
    await mockPage.unroute("**/api/v1/account/identities");
    await mockPage.route("**/api/v1/account/identities", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          has_password: false,
          usable_auth_methods_count: 1,
          identities: [
            {
              provider: "google",
              provider_email: "googleuser@gmail.com",
              is_email_verified: true,
              created_at: "2026-01-01T00:00:00Z",
            },
          ],
        }),
      });
    });
    await mockPage.route(
      "**/api/v1/account/reauthenticate/exchange",
      async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            reauth_token: "mock-google-reauth-proof",
            expires_in: 300,
            purpose: "set_password",
            target: null,
            auth_method: "google_fresh_reauth",
          }),
        });
      },
    );

    await mockPage.goto(`${BASE_URL}/?section=settings&reauth_status=success`, {
      waitUntil: "networkidle",
    });
    await mockPage.waitForSelector("h2:has-text('Set account password')", {
      timeout: 10000,
    });

    await context.close();
    await mockContext.close();
    console.log("ALL ACCOUNT SETTINGS E2E SCENARIOS PASSED!");
  } finally {
    if (browser) await browser.close();
    cleanup();
  }
  process.exit(0);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
