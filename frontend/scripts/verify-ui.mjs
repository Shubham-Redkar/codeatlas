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
  console.log("Starting browser verification with Playwright...");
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

  // Navigate to Code Explorer
  console.log("Navigating to Code Explorer...");
  await navigateTo(page, "Code Explorer");

  // Measure editor container dimensions
  const editorContainer = page.locator(".monaco-editor, [data-slot='card']").first();
  await editorContainer.waitFor({ state: "visible" });
  const editorBox = await editorContainer.boundingBox();
  console.log("Code Explorer editor element bounding box:", editorBox);

  // Take Code Explorer screenshot
  await page.screenshot({
    path: path.join(SCREENSHOTS_DIR, "code-explorer-desktop-1920x1080.png"),
    fullPage: false,
  });

  // Navigate to Dependency Graph
  console.log("Navigating to Dependency Graph...");
  await navigateTo(page, "Dependency Graph");

  // Click file selector button to open dropdown
  console.log("Opening file selector dropdown...");
  const triggerBtn = page.locator("#file-select-btn");
  await triggerBtn.waitFor({ state: "visible" });
  const triggerBoxBefore = await triggerBtn.boundingBox();
  console.log("Trigger button bounding box:", triggerBoxBefore);

  await triggerBtn.click();
  await page.waitForTimeout(400);

  const popover = page.locator('[role="listbox"]');
  await popover.waitFor({ state: "visible" });
  const popoverBox = await popover.boundingBox();
  console.log("Popover bounding box immediately on open:", popoverBox);

  if (triggerBoxBefore && popoverBox) {
    console.log(`Popover top: ${popoverBox.y}, Trigger bottom: ${triggerBoxBefore.y + triggerBoxBefore.height}`);
    console.log(`Vertical gap: ${popoverBox.y - (triggerBoxBefore.y + triggerBoxBefore.height)}px`);
    console.log(`Popover left: ${popoverBox.x}, Trigger left: ${triggerBoxBefore.x}`);
  }

  await page.screenshot({
    path: path.join(SCREENSHOTS_DIR, "dependency-graph-dropdown-desktop-1920x1080.png"),
  });

  // Type in filter input
  console.log("Filtering files by 'auth'...");
  const filterInput = popover.locator('input[placeholder*="Filter files"]');
  await filterInput.fill("auth");
  await page.waitForTimeout(400);

  await page.screenshot({
    path: path.join(SCREENSHOTS_DIR, "dependency-graph-filter-auth.png"),
  });

  // Select the auth file
  const authOption = popover.locator('button:has-text("auth_service.py")').first();
  if (await authOption.count() > 0) {
    await authOption.click();
    await page.waitForTimeout(400);

    // Click Load Graph
    console.log("Loading graph for selected file...");
    await page.click('button:has-text("Load Graph")');
    await page.waitForTimeout(2000);

    await page.screenshot({
      path: path.join(SCREENSHOTS_DIR, "dependency-graph-loaded-desktop-1920x1080.png"),
    });
  }

  // Toggle Theme to Dark
  console.log("Toggling theme...");
  const allBtns = await page.locator("header button").all();
  for (const b of allBtns) {
    const html = await b.innerHTML();
    if (html.includes("lucide-sun") || html.includes("lucide-moon")) {
      await b.click();
      await page.waitForTimeout(600);
      break;
    }
  }

  await page.screenshot({
    path: path.join(SCREENSHOTS_DIR, "dependency-graph-darkmode-1920x1080.png"),
  });

  await page.close();
  await recordContext.close();

  // 2. Test other viewports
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
    await p.screenshot({
      path: path.join(SCREENSHOTS_DIR, `code-explorer-${vp.name}.png`),
    });

    // Dependency Graph
    await navigateTo(p, "Dependency Graph");

    const btn = p.locator("#file-select-btn");
    await btn.waitFor({ state: "visible" });
    await btn.click();
    await p.waitForTimeout(400);

    const drop = p.locator('[role="listbox"]');
    if ((await drop.count()) > 0) {
      const dBox = await drop.boundingBox();
      console.log(`[${vp.name}] Dropdown box:`, dBox);
    }

    await p.screenshot({
      path: path.join(SCREENSHOTS_DIR, `dependency-graph-dropdown-${vp.name}.png`),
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
