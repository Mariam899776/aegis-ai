import { chromium } from "playwright";

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
const errors = [];
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
page.on("pageerror", (e) => errors.push(String(e)));

const email = `owner-${Date.now()}@example.com`;
const password = "correct-horse-battery-9";

await page.goto("http://127.0.0.1:5173/", { waitUntil: "networkidle" });
await page.waitForURL("**/login");
await page.screenshot({ path: "/tmp/aegis-run/m2-login.png" });

await page.goto("http://127.0.0.1:5173/register", { waitUntil: "networkidle" });
await page.fill("#organization_name", "Northwind Industrial Group");
await page.fill("#full_name", "Mariam Shebl");
await page.fill("#email", email);
await page.fill("#password", password);
await page.click("button[type=submit]");
await page.waitForURL("http://127.0.0.1:5173/", { timeout: 15000 });
await page.waitForTimeout(1200);
await page.screenshot({ path: "/tmp/aegis-run/m2-dashboard.png", fullPage: true });

await page.goto("http://127.0.0.1:5173/users", { waitUntil: "networkidle" });
await page.waitForTimeout(800);
await page.screenshot({ path: "/tmp/aegis-run/m2-users.png", fullPage: true });

await page.goto("http://127.0.0.1:5173/roles", { waitUntil: "networkidle" });
await page.waitForTimeout(800);
await page.screenshot({ path: "/tmp/aegis-run/m2-roles.png", fullPage: true });

await page.goto("http://127.0.0.1:5173/audit", { waitUntil: "networkidle" });
await page.waitForTimeout(800);
await page.screenshot({ path: "/tmp/aegis-run/m2-audit.png", fullPage: true });

await page.goto("http://127.0.0.1:5173/organization", { waitUntil: "networkidle" });
await page.waitForTimeout(600);
await page.screenshot({ path: "/tmp/aegis-run/m2-organization.png" });

// Add a member through the UI, then confirm the row appears.
await page.goto("http://127.0.0.1:5173/users", { waitUntil: "networkidle" });
await page.fill("#full_name", "Yousef Analyst");
await page.fill("#email", `analyst-${Date.now()}@example.com`);
await page.fill("#password", "member-passphrase-2026");
await page.selectOption("#role", "analyst");
await page.click("button[type=submit]");
await page.waitForTimeout(1500);
await page.screenshot({ path: "/tmp/aegis-run/m2-users-added.png", fullPage: true });

const memberRows = await page.locator("tbody tr").count();
console.log("MEMBER_ROWS:" + memberRows);
console.log("CONSOLE_ERRORS:" + JSON.stringify(errors));
await browser.close();
