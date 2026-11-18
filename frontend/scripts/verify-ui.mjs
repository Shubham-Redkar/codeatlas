import { chromium } from "playwright";
import fs from "fs";
import path from "path";

const ARTIFACT_DIR = "/home/shubham/.gemini/antigravity/brain/140f8367-614c-4aff-ae36-de726e9c31e8";
const SCREENSHOTS_DIR = path.join(ARTIFACT_DIR, "screenshots");
const VIDEOS_DIR = path.join(ARTIFACT_DIR, "recordings");

fs.mkdirSync(SCREENSHOTS_DIR, { recursive: true });
fs.mkdirSync(VIDEOS_DIR, { recursive: true });

const ACTIVE_REPO = {
  id: "cea21f4b-1395-46c7-aa23-b84acf5ce51a",
  name: "pulseops",
  url: "https://github.com/Shubham-Redkar/pulseops",
  branch: "main",
  file_count: 131,
  commit_sha: "c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
  status: "completed",
  created_at: new Date().toISOString(),
  updated_at: new Date().toISOString(),
};

async function navigateTo(page, sectionTitle) {
  const vp = page.viewportSize();
  const isMobile = (vp?.width || 1920) < 768;

  if (isMobile) {
    const hamburger = page.locator('button[aria-label="Open navigation sidebar"]');
    if (await hamburger.isVisible()) {
      await hamburger.click();
      await page.waitForTimeout(300);
    }
  }

  const navBtn = page
    .locator(`button:has-text("${sectionTitle}"):visible, button[aria-label="${sectionTitle}"]:visible`)
    .first();
  await navBtn.waitFor({ state: "visible" });
  await navBtn.click();
  await page.waitForTimeout(600);
}

async function runVerification() {
  console.log("Starting comprehensive browser verification with Playwright...");
  const browser = await chromium.launch({ headless: true });

  const viewports = [
    { name: "desktop-1920x1080", width: 1920, height: 1080 },
    { name: "laptop-1366x768", width: 1366, height: 768 },
    { name: "tablet-768x1024", width: 768, height: 1024 },
    { name: "mobile-375x812", width: 375, height: 812 },
  ];

  // 1. Desktop 1920x1080 with video recording
  console.log("\n--- Recording Desktop Interaction (1920x1080) ---");
  const recordContext = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir: VIDEOS_DIR, size: { width: 1920, height: 1080 } },
  });

  await recordContext.addInitScript((repo) => {
    window.localStorage.setItem("codeatlas-active-repo", JSON.stringify(repo));
  }, ACTIVE_REPO);

  const page = await recordContext.newPage();
  await page.goto("http://localhost:3000", { waitUntil: "networkidle" });
  await page.waitForTimeout(1000);

  // --- Step 1: Navigate to Code Explorer ---
  console.log("Navigating to Code Explorer...");
  await navigateTo(page, "Code Explorer");
  await page.waitForTimeout(1500);

  // Filter for README.md and click it
  console.log("Selecting README.md in Code Explorer...");
  const fileSearchInput = page.locator('input[placeholder*="Filter files"]');
  await fileSearchInput.fill("README");
  await page.waitForTimeout(300);

  const readmeBtn = page.locator('button:has-text("README.md")').first();
  await readmeBtn.waitFor({ state: "visible" });
  await readmeBtn.click();

  // Wait for source content to load in Monaco Editor
  console.log("Waiting for README.md source code to appear in Monaco...");
  const monacoEditor = page.locator(".monaco-editor");
  await monacoEditor.waitFor({ state: "visible" });
  await page.waitForTimeout(2500);

  const editorTextReadme = await monacoEditor.innerText();
  console.log("Monaco loaded README sample text:", editorTextReadme.slice(0, 100));

  await page.screenshot({
    path: path.join(SCREENSHOTS_DIR, "code-explorer-readme-source.png"),
  });

  // Now filter for Python file: auth_service.py
  console.log("Selecting app/services/auth_service.py in Code Explorer...");
  await fileSearchInput.fill("auth_service");
  await page.waitForTimeout(300);

  const authFileBtn = page.locator('button:has-text("auth_service.py")').first();
  await authFileBtn.waitFor({ state: "visible" });
  await authFileBtn.click();
  await page.waitForTimeout(2500);

  const editorTextAuth = await monacoEditor.innerText();
  console.log("Monaco loaded Python sample text:", editorTextAuth.slice(0, 100));

  await page.screenshot({
    path: path.join(SCREENSHOTS_DIR, "code-explorer-python-source.png"),
  });

  // --- Step 2: Navigate to Dependency Graph ---
  console.log("Navigating to Dependency Graph...");
  await navigateTo(page, "Dependency Graph");
  await page.waitForTimeout(1000);

  const triggerBtn = page.locator("#file-select-btn");
  await triggerBtn.waitFor({ state: "visible" });
  const triggerBox = await triggerBtn.boundingBox();
  await triggerBtn.click();
  await page.waitForTimeout(300);

  const popover = page.locator('[role="listbox"]');
  await popover.waitFor({ state: "visible" });
  const popoverBox = await popover.boundingBox();

  if (triggerBox && popoverBox) {
    console.log(`Dropdown gap: ${popoverBox.y - (triggerBox.y + triggerBox.height)}px`);
    console.log(`Dropdown left diff: ${popoverBox.x - triggerBox.x}px`);
  }

  // Filter and select auth_service.py
  const filterInput = popover.locator('input[placeholder*="Filter files"]');
  await filterInput.fill("auth");
  await page.waitForTimeout(300);

  const authOption = popover.locator('button:has-text("auth_service.py")').first();
  if (await authOption.count() > 0) {
    await authOption.click();
    await page.waitForTimeout(300);
    await page.click('button:has-text("Load Graph")');
    await page.waitForTimeout(2000);
  }

  await page.screenshot({
    path: path.join(SCREENSHOTS_DIR, "dependency-graph-source-verified.png"),
  });

  // --- Step 3: Navigate to Hybrid Reasoning ---
  console.log("Navigating to Hybrid Reasoning...");
  await navigateTo(page, "Hybrid Reasoning");
  await page.waitForTimeout(1000);

  await page.screenshot({
    path: path.join(SCREENSHOTS_DIR, "hybrid-reasoning-verified.png"),
  });

  // --- Step 4: Toggle Dark Mode ---
  console.log("Toggling theme to dark mode...");
  const allBtns = await page.locator("header button").all();
  for (const b of allBtns) {
    const html = await b.innerHTML();
    if (html.includes("lucide-sun") || html.includes("lucide-moon")) {
      await b.click();
      await page.waitForTimeout(500);
      break;
    }
  }

  // Navigate back to Code Explorer in Dark Mode
  await navigateTo(page, "Code Explorer");
  await page.waitForTimeout(1500);

  await page.screenshot({
    path: path.join(SCREENSHOTS_DIR, "code-explorer-darkmode-source.png"),
  });

  await page.close();
  await recordContext.close();

  // --- Step 5: Test Remaining Viewports ---
  for (const vp of viewports.slice(1)) {
    console.log(`\n--- Testing ${vp.name} (${vp.width}x${vp.height}) ---`);
    const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
    await ctx.addInitScript((repo) => {
      window.localStorage.setItem("codeatlas-active-repo", JSON.stringify(repo));
    }, ACTIVE_REPO);

    const p = await ctx.newPage();
    await p.goto("http://localhost:3000", { waitUntil: "networkidle" });
    await p.waitForTimeout(800);

    // Code Explorer
    await navigateTo(p, "Code Explorer");
    await p.waitForTimeout(1200);

    await p.screenshot({
      path: path.join(SCREENSHOTS_DIR, `code-explorer-${vp.name}.png`),
    });

    // Dependency Graph
    await navigateTo(p, "Dependency Graph");
    await p.waitForTimeout(600);

    const btn = p.locator("#file-select-btn");
    await btn.waitFor({ state: "visible" });
    await btn.click();
    await p.waitForTimeout(400);

    await p.screenshot({
      path: path.join(SCREENSHOTS_DIR, `dependency-graph-${vp.name}.png`),
    });

    await ctx.close();
  }

  await browser.close();
  console.log("\nAll browser verifications finished successfully!");
}

runVerification().catch((err) => {
  console.error("Verification failed:", err);
  process.exit(1);
});
