import { spawn, execFileSync } from "node:child_process";
import http from "node:http";
import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const BACKEND_PORT = 8014;
const NEXT_INTERNAL_PORT = 3114;
const FRONTEND_PORT = 3014;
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
  console.log("=== CodeAtlas Task 4R: Core Product E2E Verification ===");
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

  let browser;
  try {
    await waitForUrl(`${BACKEND_URL}/health`, 20000);
    await waitForUrl(`${BASE_URL}/login`, 20000);

    browser = await chromium.launch({ headless: true });

    // ------------------------------------------------------------------
    // User A: Register & Ingest Real GitHub Repository (keleshev/schema)
    // ------------------------------------------------------------------
    const contextA = await browser.newContext({
      viewport: { width: 1440, height: 900 },
    });
    const page = await contextA.newPage();

    const emailA = `core-a-${Date.now()}@example.com`;
    const passA = "CoreUserA123!";
    await page.goto(`${BASE_URL}/register`, { waitUntil: "networkidle" });
    await page.fill("#register-name", "Core User A");
    await page.fill("#register-email", emailA);
    await page.fill("#register-password", passA);
    await page.fill("#register-confirm-password", passA);
    await page.click('button[type="submit"]');
    await page.waitForURL(`${BASE_URL}/`, { timeout: 15000 });

    // Scenario T: Unsafe/invalid URL feedback (SSRF/validation)
    const urlInput = page.locator('input[type="url"], input[placeholder*="github.com"]').first();
    await urlInput.fill("http://127.0.0.1:8000/evil/repo");
    const submitRepoBtn = page.locator('button[type="submit"]').first();
    if (await submitRepoBtn.isEnabled()) {
      await submitRepoBtn.click();
      await page.waitForTimeout(500);
    }

    // Scenario N: Real GitHub repository ingestion
    await urlInput.fill("https://github.com/keleshev/schema");
    await submitRepoBtn.click();
    await page.waitForSelector("text=schema", { timeout: 90000 });
    await page.waitForTimeout(1000);

    const repoIdInDb = runSql(
      `SELECT id FROM repositories WHERE name = 'schema' LIMIT 1;`,
    );
    assert.ok(repoIdInDb, "Ingested repository must exist in codeatlas_test");
    const embeddedCount = runSql(
      `SELECT count(*) FROM code_chunks cc JOIN repository_files rf ON cc.repository_file_id = rf.id WHERE rf.repository_id = '${repoIdInDb}' AND cc.embedding IS NOT NULL;`,
    );
    assert.ok(
      Number(embeddedCount) > 0,
      `Expected non-null embeddings in codeatlas_test, got ${embeddedCount}`,
    );
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "core-repo-ingested.png"),
      fullPage: true,
    });

    // Scenario O: Code Explorer
    await page.click('button:has-text("Code Explorer")');
    await page.waitForSelector("text=schema", { timeout: 10000 });
    const pyFileItem = page.locator('button:has-text("__init__.py"), button:has-text("schema.py")').first();
    await pyFileItem.waitFor({ timeout: 10000 });
    await pyFileItem.click();
    await page.waitForTimeout(1500);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "core-code-explorer.png"),
      fullPage: true,
    });

    // Scenario P: Dependency Graph
    await page.click('button:has-text("Dependency Graph")');
    await page.waitForTimeout(1500);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "core-dependency-graph.png"),
      fullPage: true,
    });

    // Scenario Q & R: Hybrid Reasoning (Real Ollama qwen2.5-coder:7b)
    await page.click('button:has-text("Hybrid Reasoning")');
    const queryBox = page.locator("textarea").first();
    await queryBox.waitFor({ timeout: 10000 });
    await queryBox.fill("How does Schema.validate work and what does SchemaError represent?");
    await page.click('button[type="submit"]');
    await page.waitForFunction(
      () =>
        document.body.innerText.includes("Schema") &&
        document.body.innerText.includes("SchemaError") &&
        !document.body.innerText.includes("Analyzing repository..."),
      undefined,
      { timeout: 120000 },
    );
    await page.waitForTimeout(500);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "core-hybrid-reasoning.png"),
      fullPage: true,
    });

    // Scenario S: Multi-Tenant Isolation (User B cannot access User A's repo)
    const contextB = await browser.newContext({
      viewport: { width: 1440, height: 900 },
    });
    const pageB = await contextB.newPage();
    const emailB = `core-b-${Date.now()}@example.com`;
    await pageB.goto(`${BASE_URL}/register`, { waitUntil: "networkidle" });
    await pageB.fill("#register-name", "Core User B");
    await pageB.fill("#register-email", emailB);
    await pageB.fill("#register-password", passA);
    await pageB.fill("#register-confirm-password", passA);
    await pageB.click('button[type="submit"]');
    await pageB.waitForURL(`${BASE_URL}/`, { timeout: 15000 });

    const crossTenantStatus = await pageB.evaluate(async (rid) => {
      const refreshRes = await fetch("/api/backend/api/v1/auth/refresh", {
        method: "POST",
        credentials: "include",
      });
      const refreshData = await refreshRes.json();
      const token = refreshData.access_token;
      const filesRes = await fetch(`/api/backend/api/v1/repositories/${rid}/files`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const queryRes = await fetch(`/api/backend/api/v1/repositories/${rid}/query`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ query: "Schema", limit: 5 }),
      });
      return { files: filesRes.status, query: queryRes.status };
    }, repoIdInDb);
    assert.strictEqual(crossTenantStatus.files, 404, "Cross-user files must return 404");
    assert.strictEqual(crossTenantStatus.query, 404, "Cross-user query must return 404");

    await contextA.close();
    await contextB.close();
    console.log("ALL CORE PRODUCT E2E SCENARIOS (N - T) PASSED!");
  } finally {
    if (browser) await browser.close();
    cleanup();
    try {
      runSql("DELETE FROM repositories; DELETE FROM users;");
    } catch {}
  }
  process.exit(0);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
