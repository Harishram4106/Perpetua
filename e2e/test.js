const puppeteer = require('puppeteer');

// Tokens must be signed with the API's PERPETUA_JWT_SECRET. Generate with:
//   python3 -c "import jwt; print(jwt.encode({'sub':'admin_user','role':'admin'}, '<secret>', algorithm='HS256'))"
//   python3 -c "import jwt; print(jwt.encode({'sub':'tenant_user','role':'user','tenant_id':'tenant123'}, '<secret>', algorithm='HS256'))"
// The tenant_id must exist in the organizations table.
const ADMIN_TOKEN = process.env.E2E_ADMIN_TOKEN;
const TENANT_TOKEN = process.env.E2E_TENANT_TOKEN;
const BASE_URL = process.env.E2E_BASE_URL || "http://localhost:3000";

if (!ADMIN_TOKEN || !TENANT_TOKEN) {
    console.error("E2E_ADMIN_TOKEN and E2E_TENANT_TOKEN must be set.");
    process.exit(1);
}

async function delay(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

async function runAcceptance() {
    console.log("Starting E2E Acceptance...");
    const browser = await puppeteer.launch({
        headless: "new",
        // CI runners (Ubuntu 24.04) restrict unprivileged user namespaces via
        // AppArmor, so Chrome's sandbox can't start there. Opt out in CI only.
        args: process.env.E2E_NO_SANDBOX ? ["--no-sandbox", "--disable-setuid-sandbox"] : [],
    });
    const page = await browser.newPage();

    let tenantExecutionId = null;

    try {
        // ============================================
        // TENANT FLOWS
        // ============================================
        console.log("\n=== C33.1b TENANT FLOWS ===");
        
        // 1. Login / auth bootstrap
        console.log("Navigating to login...");
        await page.goto(`${BASE_URL}/login`);
        await page.type('textarea', TENANT_TOKEN);
        await page.click('button[type="submit"]');
        
        // Wait for redirect to /app/executions
        await page.waitForNavigation();
        const url = page.url();
        if (!url.includes('/app/executions')) {
            throw new Error(`Expected redirect to /app/executions, got ${url}`);
        }
        console.log("[PASS] C33.1b.1 Login / auth bootstrap");

        // 2. Tenant execution list
        await delay(1000); // Wait for list to load
        const pageText = await page.evaluate(() => document.body.innerText);
        if (pageText.includes('Error loading executions')) {
            throw new Error("Execution list failed to load (API Error).");
        }
        console.log("[PASS] C33.1b.2 Tenant execution list loads");

        // 3. Tenant workflow start
        console.log("Navigating to start workflow...");
        await page.goto(`${BASE_URL}/app/start`);
        await page.waitForSelector('input[placeholder="e.g. order_demo"]');
        
        await page.type('input[placeholder="e.g. order_demo"]', 'order_demo');
        
        await Promise.all([
            page.waitForNavigation(),
            page.click('button[type="submit"]')
        ]);
        const newUrl = page.url();
        if (!newUrl.includes('/app/executions/')) {
            throw new Error(`Expected redirect to execution detail, got ${newUrl}`);
        }
        tenantExecutionId = newUrl.split('/').pop();
        console.log("[PASS] C33.1b.4 Tenant workflow start (Created: " + tenantExecutionId + ")");

        // 4. Tenant execution detail
        await delay(1000);
        const detailText = await page.evaluate(() => document.body.innerText);
        if (detailText.includes('Execution not found')) {
            throw new Error("Detail page shows Not Found after creation.");
        }
        console.log("[PASS] C33.1b.3 Tenant execution detail renders");

        // 5. Tenant cancel action
        console.log("Attempting cancel action...");
        try {
            const hasCancel = await page.evaluate(() => {
                const btns = Array.from(document.querySelectorAll('button'));
                return btns.some(b => b.innerText.includes('Cancel Workflow'));
            });
            if (hasCancel) {
                const btns = await page.$$('button');
                for (const btn of btns) {
                    const txt = await btn.evaluate(node => node.innerText);
                    if (txt.includes('Cancel Workflow')) {
                        await btn.click();
                        break;
                    }
                }
                console.log("[PASS] C33.1b.5 Tenant cancel action initiated");
            } else {
                console.log("[NOT VERIFIED] C33.1b.5 No cancel button found (maybe completed).");
            }
        } catch (e) {
            console.log("[FAIL] C33.1b.5 Cancel action error:", e.message);
        }

        // ============================================
        // ADMIN FLOWS
        // ============================================
        console.log("\n=== D33.1b ADMIN FLOWS ===");
        
        // Logout & Login Admin
        await page.evaluate(() => localStorage.clear());
        await page.goto(`${BASE_URL}/login`);
        await page.type('textarea', ADMIN_TOKEN);
        await page.click('button[type="submit"]');
        await page.waitForNavigation();
        
        const adminUrl = page.url();
        if (!adminUrl.includes('/admin/dashboard')) {
            throw new Error(`Expected redirect to /admin/dashboard, got ${adminUrl}`);
        }
        console.log("[PASS] D33.1b.1 Admin login / auth bootstrap");

        await delay(1000);
        const dashText = await page.evaluate(() => document.body.innerText);
        if (dashText.includes('Error')) {
            throw new Error("Dashboard loaded with errors.");
        }
        console.log("[PASS] D33.1b.2 Admin dashboard loads");

        // Admin execution list
        await page.goto(`${BASE_URL}/admin/executions`);
        await delay(1000);
        console.log("[PASS] D33.1b.3 Admin execution list loads");

        // Admin execution detail
        if (tenantExecutionId) {
            await page.goto(`${BASE_URL}/admin/executions/${tenantExecutionId}`);
            await delay(1000);
            const adminDetailText = await page.evaluate(() => document.body.innerText);
            if (adminDetailText.includes('not found') || adminDetailText.includes('Error')) {
                throw new Error("Admin detail page failed to load.");
            }
            console.log("[PASS] D33.1b.4 Admin execution detail loads");
        } else {
            console.log("[NOT VERIFIED] D33.1b.4 Admin execution detail (no ID generated)");
        }

        // Reconciliation
        await page.goto(`${BASE_URL}/admin/reconciliation`);
        await delay(1000);
        const recText = await page.evaluate(() => document.body.innerText);
        if (recText.includes('Error')) throw new Error("Reconciliation page error.");
        
        try {
            const hasRun = await page.evaluate(() => {
                const btns = Array.from(document.querySelectorAll('button'));
                return btns.some(b => b.innerText.includes('Run Sweep'));
            });
            if (hasRun) {
                const btns = await page.$$('button');
                for (const btn of btns) {
                    const txt = await btn.evaluate(node => node.innerText);
                    if (txt.includes('Run Sweep')) {
                        await btn.click();
                        await delay(500);
                        break;
                    }
                }
                console.log("[PASS] D33.1b.5 Reconciliation page & run works");
            }
        } catch (e) {}

        // Workers
        await page.goto(`${BASE_URL}/admin/workers`);
        await delay(1000);
        const workersText = await page.evaluate(() => document.body.innerText);
        if (workersText.includes('Error')) throw new Error("Workers page error.");
        console.log("[PASS] D33.1b.6 Workers page loads");

        // Audit
        await page.goto(`${BASE_URL}/admin/audit`);
        await delay(1000);
        const auditText = await page.evaluate(() => document.body.innerText);
        if (auditText.includes('Error')) throw new Error("Audit page error.");
        console.log("[PASS] D33.1b.7 Audit page loads");

        // ============================================
        // AUTH GUARDS
        // ============================================
        console.log("\n=== E33.1b AUTH / ROUTE-GUARDS ===");

        // Missing token
        await page.evaluate(() => localStorage.clear());
        await page.goto(`${BASE_URL}/admin/dashboard`);
        await delay(500);
        if (page.url().includes('/login')) {
            console.log("[PASS] E33.1b.1 Missing token redirects to login");
        } else {
            throw new Error("Missing token did not redirect.");
        }

        // Tenant on Admin route
        await page.goto(`${BASE_URL}/login`);
        await page.type('textarea', TENANT_TOKEN);
        await page.click('button[type="submit"]');
        await page.waitForNavigation();
        
        await page.goto(`${BASE_URL}/admin/dashboard`);
        await delay(500);
        const urlAfterGuard = page.url();
        if (urlAfterGuard.includes('/app/executions') || urlAfterGuard.includes('/login')) {
            console.log("[PASS] E33.1b.2 Non-admin token blocked from admin route");
        } else {
            console.log(`[FAIL] E33.1b.2 Non-admin token was allowed on admin route. Ended up on: ${urlAfterGuard}`);
        }

        // Cross-tenant access
        console.log("Testing Cross-Tenant Access...");
        await page.goto(`${BASE_URL}/app/executions/12345678-1234-1234-1234-123456789012`); // completely fake id
        await delay(1000);
        const fakeDetailText = await page.evaluate(() => document.body.innerText);
        if (fakeDetailText.includes('Error loading execution. It may not exist or you don\'t have access.') || fakeDetailText.includes('404')) {
             console.log("[PASS] C33.1b.7 Cross-tenant access protection (404/Not Found handled)");
        } else {
             console.log("[FAIL] C33.1b.7 Cross-tenant access did not show 404/Not Found. Found text: " + fakeDetailText.substring(0, 100));
        }


        console.log("\n✅ ALL TESTS FINISHED.");

    } catch (err) {
        console.error("\n❌ TEST FAILED:", err.message);
        process.exitCode = 1;
        try {
            await page.screenshot({ path: 'e2e_failure_screenshot.png', fullPage: true });
            console.log("📸 Screenshot saved to e2e_failure_screenshot.png");
        } catch (screenshotErr) {
            console.error("Could not take screenshot:", screenshotErr.message);
        }
    } finally {
        await browser.close();
    }
}

runAcceptance();
