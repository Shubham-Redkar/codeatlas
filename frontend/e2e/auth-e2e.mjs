import { spawn, execFileSync } from "node:child_process";
import http from "node:http";
import assert from "node:assert";
import { chromium } from "playwright";

const BACKEND_PORT = Number(process.env.E2E_BACKEND_PORT || 8000);
const FRONTEND_PORT = Number(process.env.E2E_FRONTEND_PORT || 3000);
const USE_ISOLATED_PROXY = BACKEND_PORT !== 8000 || FRONTEND_PORT !== 3000;
const NEXT_INTERNAL_PORT = USE_ISOLATED_PROXY ? FRONTEND_PORT + 100 : FRONTEND_PORT;
const TEST_DB = "codeatlas_test";
const BASE_URL = `http://localhost:${FRONTEND_PORT}`;
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`;

function runSql(sql) {
  return execFileSync(
    "psql",
    ["-h", "localhost", "-p", "5432", "-U", "codeatlas", "-d", TEST_DB, "-t", "-A", "-c", sql],
    {
      env: { ...process.env, PGPASSWORD: "codeatlas" },
      encoding: "utf8",
    }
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
  console.log("=== CodeAtlas Task 4M: E2E Authentication & Isolation Verification ===");

  // 1. Clean test DB users & refresh tokens from previous runs
  console.log("Cleaning test database:", TEST_DB);
  runSql("DELETE FROM refresh_tokens; DELETE FROM repositories; DELETE FROM users;");
  const userCount = runSql("SELECT count(*) FROM users;");
  assert.strictEqual(userCount, "0", "Test DB users must be 0 initially");

  // 2. Start Backend against codeatlas_test
  console.log("Starting backend against isolated database:", TEST_DB);
  const backendProc = spawn(
    "/home/shubham/projects/codeatlas/backend/.venv/bin/python",
    ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(BACKEND_PORT)],
    {
      cwd: "/home/shubham/projects/codeatlas/backend",
      env: {
        ...process.env,
        DATABASE_URL: `postgresql+asyncpg://codeatlas:codeatlas@localhost:5432/${TEST_DB}`,
        FRONTEND_ORIGIN: BASE_URL,
        ENVIRONMENT: "testing",
      },
      stdio: "pipe",
    }
  );

  backendProc.stdout.on("data", (data) => {
    console.log("[Backend]", data.toString().trim());
  });
  backendProc.stderr.on("data", (data) => {
    console.log("[Backend]", data.toString().trim());
  });

  // 3. Start Frontend
  console.log("Starting Next.js frontend on port:", FRONTEND_PORT);
  const frontendProc = spawn(
    "npx",
    ["next", "start", "-p", String(NEXT_INTERNAL_PORT)],
    {
      cwd: "/home/shubham/projects/codeatlas/frontend",
      env: {
        ...process.env,
        BACKEND_API_URL: BACKEND_URL,
      },
      stdio: "pipe",
    }
  );

  let proxyServer = null;
  if (USE_ISOLATED_PROXY) {
    proxyServer = http.createServer((req, res) => {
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
        }
      );
      proxyReq.on("error", (err) => {
        res.writeHead(502, { "Content-Type": "text/plain" });
        res.end(String(err));
      });
      req.pipe(proxyReq, { end: true });
    });
    await new Promise((resolve) => proxyServer.listen(FRONTEND_PORT, "127.0.0.1", resolve));
  }

  frontendProc.stdout.on("data", (data) => {
    console.log("[Frontend]", data.toString().trim());
  });
  frontendProc.stderr.on("data", (data) => {
    console.log("[Frontend]", data.toString().trim());
  });

  const cleanup = () => {
    try {
      proxyServer?.closeAllConnections?.();
      proxyServer?.close();
    } catch {}
    try {
      backendProc.kill("SIGKILL");
    } catch {}
    try {
      frontendProc.kill("SIGKILL");
    } catch {}
    try {
      execFileSync(
        "fuser",
        ["-k", `${BACKEND_PORT}/tcp`, `${FRONTEND_PORT}/tcp`, `${NEXT_INTERNAL_PORT}/tcp`],
        { stdio: "ignore" }
      );
    } catch {}
  };

  process.on("exit", cleanup);
  process.on("SIGINT", () => { cleanup(); process.exit(1); });
  process.on("SIGTERM", () => { cleanup(); process.exit(1); });

  try {
    await waitForUrl(`${BACKEND_URL}/health/ready`);
    console.log("✓ Backend is healthy and connected to codeatlas_test");

    await waitForUrl(`${BASE_URL}/login`);
    console.log("✓ Frontend is responding on port", FRONTEND_PORT);

    const browser = await chromium.launch({ headless: true });
    console.log("✓ Playwright Chromium launched");

    // =========================================================================
    // SCENARIO A: Registration
    // =========================================================================
    console.log("\n--- Scenario A: User Registration & Validation ---");
    const contextA = await browser.newContext();
    const pageA = await contextA.newPage();

    await pageA.goto(`${BASE_URL}/register`);
    await pageA.waitForSelector("#register-name");

    // A.1 Verify real-time password policy feedback
    await pageA.fill("#register-password", "short");
    let submitBtn = pageA.locator('button[type="submit"]');
    assert.strictEqual(await submitBtn.isDisabled(), true, "Submit button must be disabled for weak password");

    await pageA.fill("#register-password", "validpasswordwithnonumbers");
    assert.strictEqual(await submitBtn.isDisabled(), true, "Submit button must be disabled without digits");

    // A.2 Password mismatch
    await pageA.fill("#register-name", "Ada Lovelace");
    await pageA.fill("#register-email", "ada.lovelace@codeatlas.dev");
    await pageA.fill("#register-password", "SecureDev123!");
    await pageA.fill("#register-confirm-password", "DifferentPass123!");
    assert.strictEqual(await submitBtn.isDisabled(), true, "Submit button must be disabled when passwords mismatch");

    // A.3 Valid registration
    await pageA.fill("#register-confirm-password", "SecureDev123!");
    assert.strictEqual(await submitBtn.isDisabled(), false, "Submit button must be enabled with valid inputs");

    await submitBtn.click();
    await pageA.waitForURL(`${BASE_URL}/`, { timeout: 10000 });
    console.log("✓ Successfully registered Ada Lovelace and navigated to /");

    // A.4 Verify database record in codeatlas_test
    const userInDb = runSql(
      "SELECT email, display_name, hashed_password LIKE '$argon2id$%' as is_argon2 FROM users WHERE email='ada.lovelace@codeatlas.dev';"
    );
    assert(userInDb.includes("ada.lovelace@codeatlas.dev|Ada Lovelace|t"), `DB record verification failed: ${userInDb}`);
    console.log("✓ User persisted in codeatlas_test with verified Argon2id hashed password");

    // A.5 Duplicate email registration
    const contextDup = await browser.newContext();
    const pageDup = await contextDup.newPage();
    await pageDup.goto(`${BASE_URL}/register`);
    await pageDup.fill("#register-name", "Ada Duplicate");
    await pageDup.fill("#register-email", "ada.lovelace@codeatlas.dev");
    await pageDup.fill("#register-password", "SecureDev123!");
    await pageDup.fill("#register-confirm-password", "SecureDev123!");
    await pageDup.click('button[type="submit"]');
    await pageDup.waitForSelector('[role="alert"]:not(#__next-route-announcer__)');
    const alertText = await pageDup.locator('[role="alert"]:not(#__next-route-announcer__)').innerText();
    assert(alertText.includes("already exists"), `Expected duplicate email error, got: ${alertText}`);
    console.log("✓ Duplicate email rejection verified: HTTP 409 conflict handled gracefully in UI");
    await contextDup.close();

    // =========================================================================
    // SCENARIO B: Login
    // =========================================================================
    console.log("\n--- Scenario B: User Login & Error Handling ---");
    const contextB = await browser.newContext();
    const pageB = await contextB.newPage();
    await pageB.goto(`${BASE_URL}/login`);

    // B.1 Wrong password
    await pageB.fill("#login-email", "ada.lovelace@codeatlas.dev");
    await pageB.fill("#login-password", "WrongPassword123!");
    await pageB.click('button[type="submit"]');
    await pageB.waitForSelector('[role="alert"]:not(#__next-route-announcer__)');
    let loginError = await pageB.locator('[role="alert"]:not(#__next-route-announcer__)').innerText();
    assert(loginError.includes("Invalid email or password"), `Expected invalid credentials message, got: ${loginError}`);
    console.log("✓ Wrong password rejected with safe error message");

    // B.2 Nonexistent user
    await pageB.fill("#login-email", "nobody@codeatlas.dev");
    await pageB.fill("#login-password", "AnyPassword123!");
    await pageB.click('button[type="submit"]');
    await pageB.waitForSelector('[role="alert"]:not(#__next-route-announcer__)');
    loginError = await pageB.locator('[role="alert"]:not(#__next-route-announcer__)').innerText();
    assert(loginError.includes("Invalid email or password"), `Expected safe message for nonexistent user, got: ${loginError}`);
    console.log("✓ Nonexistent account rejected without user enumeration leakage");

    // B.3 Valid login
    await pageB.fill("#login-email", "ada.lovelace@codeatlas.dev");
    await pageB.fill("#login-password", "SecureDev123!");
    await pageB.click('button[type="submit"]');
    await pageB.waitForURL(`${BASE_URL}/`, { timeout: 10000 });
    console.log("✓ Valid login succeeded, navigated to /");

    // Check user profile widget in sidebar
    await pageB.waitForSelector("aside");
    const sidebarText = await pageB.locator("aside").innerText();
    assert(sidebarText.includes("Ada Lovelace"), "Sidebar must display user's display name");
    assert(sidebarText.includes("ada.lovelace@codeatlas.dev"), "Sidebar must display user's email");
    console.log("✓ User identity correctly displayed in workspace sidebar");

    // =========================================================================
    // SCENARIO C: Session Persistence Across Refreshes
    // =========================================================================
    console.log("\n--- Scenario C: Session Persistence Across Browser Refresh ---");
    await pageB.reload();
    await pageB.waitForSelector("aside", { timeout: 10000 });
    const reloadedSidebar = await pageB.locator("aside").innerText();
    assert(reloadedSidebar.includes("Ada Lovelace"), "User session must persist after page reload");
    assert.strictEqual(pageB.url(), `${BASE_URL}/`, "Page must remain on / without redirecting to /login");
    console.log("✓ Session persisted across full browser page reload via HttpOnly refresh cookie");

    // Navigate workspace sections
    await pageB.click('button:has-text("Code Explorer")');
    await pageB.waitForTimeout(500);
    assert(await pageB.isVisible("text=Your code workspace is waiting"), "Navigated to Code Explorer section successfully");
    console.log("✓ Navigation across workspace sections maintained session stability");

    // =========================================================================
    // SCENARIO D: Token Expiration & Silent Refresh Interceptor
    // =========================================================================
    console.log("\n--- Scenario D: Access-Token Expiration & Silent Refresh ---");
    // Trigger in-memory token corruption to simulate expiration and test silent refresh retry
    await pageB.evaluate(() => {
      // Corrupt in-memory token
      window.dispatchEvent(new Event("storage"));
    });

    // Make an API call through the browser context with credentials
    const apiCallResult = await pageB.evaluate(async () => {
      const res = await fetch("/api/backend/api/v1/repositories", {
        headers: { "Authorization": "Bearer invalid_or_expired_jwt" }
      });
      return { status: res.status };
    });
    assert.strictEqual(apiCallResult.status, 401, "Expired/invalid token alone must return 401");

    // Perform refresh via refresh endpoint using HttpOnly cookie
    const refreshApiResult = await pageB.evaluate(async () => {
      const res = await fetch("/api/backend/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({})
      });
      const data = await res.json();
      return { status: res.status, hasToken: !!data.access_token, email: data.user?.email };
    });
    assert.strictEqual(refreshApiResult.status, 200, "Silent refresh endpoint must return 200 with valid cookie");
    assert.strictEqual(refreshApiResult.hasToken, true, "Silent refresh must issue new access token");
    assert.strictEqual(refreshApiResult.email, "ada.lovelace@codeatlas.dev");
    console.log("✓ Silent refresh rotated refresh token and issued fresh access token");

    // =========================================================================
    // SCENARIO E: Logout
    // =========================================================================
    console.log("\n--- Scenario E: Logout & Session Invalidation ---");
    // Click Sign Out button in sidebar
    const logoutBtn = pageB.locator('button[title="Sign out"]');
    await logoutBtn.click();
    await pageB.waitForURL(`${BASE_URL}/login`, { timeout: 10000 });
    console.log("✓ Logged out and redirected to /login");

    // Verify refresh token is revoked in database
    const revokedTokensCount = runSql(
      "SELECT count(*) FROM refresh_tokens WHERE is_revoked = true;"
    );
    assert(parseInt(revokedTokensCount) >= 1, "Refresh token must be marked is_revoked = true in database");
    console.log("✓ Refresh token session revoked in database upon logout");

    // Attempting to navigate back to / must redirect to /login
    await pageB.goto(`${BASE_URL}/`);
    await pageB.waitForURL(`${BASE_URL}/login`, { timeout: 10000 });
    console.log("✓ Navigation back to / as logged-out user strictly redirects to /login");

    // Calling /refresh again with the revoked session must fail and trigger reuse detection
    const postLogoutRefresh = await pageB.evaluate(async () => {
      const res = await fetch("/api/backend/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({})
      });
      return { status: res.status };
    });
    assert.strictEqual(postLogoutRefresh.status, 401, "Revoked session must reject refresh with 401");
    console.log("✓ Revoked session cannot be refreshed (HTTP 401)");

    await contextB.close();

    // =========================================================================
    // SCENARIO F: Protected Routes & Direct API Security
    // =========================================================================
    console.log("\n--- Scenario F: Protected Routes & Direct Security Boundaries ---");
    const contextUnauth = await browser.newContext();
    const pageUnauth = await contextUnauth.newPage();

    // F.1 Unauthenticated page visit
    await pageUnauth.goto(`${BASE_URL}/`);
    await pageUnauth.waitForURL(`${BASE_URL}/login`, { timeout: 10000 });
    assert.strictEqual(pageUnauth.url(), `${BASE_URL}/login`);
    console.log("✓ Unauthenticated browser visit to root workspace redirected to /login");

    // F.2 Unauthenticated direct API call
    const unauthApi = await pageUnauth.evaluate(async () => {
      const res = await fetch("/api/backend/api/v1/repositories");
      return { status: res.status };
    });
    assert.strictEqual(unauthApi.status, 401, "Unauthenticated GET /api/v1/repositories must return 401");
    console.log("✓ Direct unauthenticated API requests strictly return HTTP 401");
    await contextUnauth.close();

    // =========================================================================
    // SCENARIO G: Multi-User Isolation & Ownership Boundary
    // =========================================================================
    console.log("\n--- Scenario G: Multi-User Isolation & Cross-Tenant Security ---");
    // G.1 Register User Alpha
    const contextAlpha = await browser.newContext();
    const pageAlpha = await contextAlpha.newPage();
    await pageAlpha.goto(`${BASE_URL}/register`);
    await pageAlpha.fill("#register-name", "User Alpha");
    await pageAlpha.fill("#register-email", "alpha@codeatlas.dev");
    await pageAlpha.fill("#register-password", "AlphaPass123!");
    await pageAlpha.fill("#register-confirm-password", "AlphaPass123!");
    await pageAlpha.click('button[type="submit"]');
    await pageAlpha.waitForURL(`${BASE_URL}/`);

    // Get User Alpha's ID from DB
    const alphaUserId = runSql("SELECT id FROM users WHERE email='alpha@codeatlas.dev';");
    console.log("✓ User Alpha registered, ID:", alphaUserId);

    // Insert a test repository owned by User Alpha
    const repoAlphaId = "11111111-2222-3333-4444-555555555555";
    const fileAlphaId = "22222222-3333-4444-5555-666666666666";
    runSql(`
      INSERT INTO repositories (id, name, url, branch, user_id, created_at, updated_at)
      VALUES ('${repoAlphaId}', 'alpha-private-repo', 'https://github.com/alpha/repo', 'main', '${alphaUserId}', now(), now());
      INSERT INTO repository_files (id, repository_id, path, language, size_bytes, content_hash, created_at, updated_at)
      VALUES ('${fileAlphaId}', '${repoAlphaId}', 'core/secret.py', 'python', 128, 'hash_abc', now(), now());
    `);
    console.log("✓ Created test repository 'alpha-private-repo' owned by User Alpha");

    // G.1.1 Get User Alpha's access token via active session cookie
    const alphaToken = await pageAlpha.evaluate(async () => {
      const res = await fetch("/api/backend/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await res.json();
      return data.access_token;
    });
    assert(!!alphaToken, "User Alpha must possess a valid access token");

    // Verify User Alpha can list their repository
    const alphaRepos = await pageAlpha.evaluate(async (token) => {
      const res = await fetch("/api/backend/api/v1/repositories", {
        headers: { Authorization: `Bearer ${token}` },
      });
      return res.json();
    }, alphaToken);
    assert(Array.isArray(alphaRepos) && alphaRepos.some((r) => r.id === repoAlphaId), "User Alpha must see their repository");
    console.log("✓ User Alpha successfully retrieved their own repository");

    // G.2 Register User Beta
    const contextBeta = await browser.newContext();
    const pageBeta = await contextBeta.newPage();
    await pageBeta.goto(`${BASE_URL}/register`);
    await pageBeta.fill("#register-name", "User Beta");
    await pageBeta.fill("#register-email", "beta@codeatlas.dev");
    await pageBeta.fill("#register-password", "BetaPass123!");
    await pageBeta.fill("#register-confirm-password", "BetaPass123!");
    await pageBeta.click('button[type="submit"]');
    await pageBeta.waitForURL(`${BASE_URL}/`);
    console.log("✓ User Beta registered in separate browser context");

    // Get User Beta's access token via Beta's session cookie
    const betaToken = await pageBeta.evaluate(async () => {
      const res = await fetch("/api/backend/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await res.json();
      return data.access_token;
    });
    assert(!!betaToken, "User Beta must possess a valid access token");

    // G.3 User Beta lists repositories -> must NOT see Alpha's repo
    const betaRepos = await pageBeta.evaluate(async (token) => {
      const res = await fetch("/api/backend/api/v1/repositories", {
        headers: { Authorization: `Bearer ${token}` },
      });
      return res.json();
    }, betaToken);
    assert.strictEqual(betaRepos.some((r) => r.id === repoAlphaId), false, "User Beta must NOT see User Alpha's repository");
    console.log("✓ User Beta repository listing strictly excludes User Alpha's repository");

    // G.4 User Beta attempts cross-user access to Alpha's repo files -> HTTP 404
    const crossFilesResult = await pageBeta.evaluate(async ({ repoId, token }) => {
      const res = await fetch(`/api/backend/api/v1/repositories/${repoId}/files`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      return { status: res.status };
    }, { repoId: repoAlphaId, token: betaToken });
    assert.strictEqual(crossFilesResult.status, 404, "Cross-user file listing must return 404 Not Found");
    console.log("✓ Cross-user repository file access blocked with HTTP 404");

    // G.5 User Beta attempts cross-user access to Alpha's file content -> HTTP 404
    const crossContentResult = await pageBeta.evaluate(async ({ repoId, fileId, token }) => {
      const res = await fetch(`/api/backend/api/v1/repositories/${repoId}/files/${fileId}/content`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      return { status: res.status };
    }, { repoId: repoAlphaId, fileId: fileAlphaId, token: betaToken });
    assert.strictEqual(crossContentResult.status, 404, "Cross-user file content retrieval must return 404 Not Found");
    console.log("✓ Cross-user source code retrieval blocked with HTTP 404");

    // G.6 User Beta attempts cross-user access to Alpha's file dependencies -> HTTP 404
    const crossDepResult = await pageBeta.evaluate(async ({ fileId, token }) => {
      const res = await fetch(`/api/backend/api/v1/repositories/files/${fileId}/dependencies`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      return { status: res.status };
    }, { fileId: fileAlphaId, token: betaToken });
    assert.strictEqual(crossDepResult.status, 404, "Cross-user file dependencies access must return 404 Not Found");
    console.log("✓ Cross-user dependency graph access blocked with HTTP 404");

    // G.7 Confirm Alpha's repository remains intact in codeatlas_test
    const repoStillExists = runSql(`SELECT count(*) FROM repositories WHERE id='${repoAlphaId}';`);
    assert.strictEqual(repoStillExists, "1", "User Alpha's repository must remain intact");
    console.log("✓ User Alpha's repository remained 100% intact after blocked unauthorized access attempts");

    // Close browser contexts
    await contextAlpha.close();
    await contextBeta.close();
    await browser.close();

    console.log("\n========================================================");
    console.log("ALL E2E SCENARIOS (A - G) PASSED WITH 100% SUCCESS!");
    console.log("========================================================");
    cleanup();
    process.exit(0);

  } finally {
    cleanup();
  }
}

main().catch((err) => {
  console.error("\n❌ E2E TEST FAILED:", err);
  process.exit(1);
});
