/**
 * Regenerate the README screenshots (docs/images/) from the live console.
 *
 * Usage (stack running: API :8000, frontend :3000):
 *   E2E_TENANT_TOKEN=<user JWT> E2E_ADMIN_TOKEN=<admin JWT> \
 *   DETAIL_EXECUTION_ID=<uuid> node screenshots.js
 */
const puppeteer = require("puppeteer");
const path = require("path");

const BASE_URL = process.env.E2E_BASE_URL || "http://localhost:3000";
const TENANT_TOKEN = process.env.E2E_TENANT_TOKEN;
const ADMIN_TOKEN = process.env.E2E_ADMIN_TOKEN;
const DETAIL_ID = process.env.DETAIL_EXECUTION_ID;
const OUT = path.join(__dirname, "..", "docs", "images");

if (!TENANT_TOKEN || !ADMIN_TOKEN || !DETAIL_ID) {
  console.error("E2E_TENANT_TOKEN, E2E_ADMIN_TOKEN, DETAIL_EXECUTION_ID required");
  process.exit(1);
}

async function shoot(page, url, file, fullPage = false) {
  await page.goto(url, { waitUntil: "networkidle0" });
  await new Promise((r) => setTimeout(r, 1200));
  await page.screenshot({ path: path.join(OUT, file), fullPage });
  console.log("captured", file);
}

(async () => {
  const browser = await puppeteer.launch({ headless: "new" });
  const page = await browser.newPage();
  await page.setViewport({ width: 1600, height: 1000, deviceScaleFactor: 2 });

  // Tenant console
  await page.goto(`${BASE_URL}/login`);
  await page.evaluate((t) => localStorage.setItem("perpetua_token", t), TENANT_TOKEN);
  await shoot(page, `${BASE_URL}/app/executions`, "workflow_list.png");
  await shoot(page, `${BASE_URL}/app/executions/${DETAIL_ID}`, "execution_detail.png", true);

  // Admin console
  await page.evaluate((t) => localStorage.setItem("perpetua_token", t), ADMIN_TOKEN);
  await shoot(page, `${BASE_URL}/admin/dashboard`, "dashboard.png");
  await shoot(page, `${BASE_URL}/admin/executions`, "admin_console.png");

  await browser.close();
})();
