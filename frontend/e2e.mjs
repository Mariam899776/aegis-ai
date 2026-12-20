import { chromium } from "playwright";

const CORPUS = "/downloads/aegis-ai/sample_data/corpus";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 980 }, deviceScaleFactor: 2 });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));

await page.goto("http://127.0.0.1:5173/register", { waitUntil: "networkidle" });
await page.fill("#organization_name", "Northwind Industrial Group");
await page.fill("#full_name", "Mariam Shebl");
await page.fill("#email", `owner-${Date.now()}@example.com`);
await page.fill("#password", "correct-horse-battery-9");
await page.click("button[type=submit]");
await page.waitForURL("http://127.0.0.1:5173/", { timeout: 20000 });

await page.goto("http://127.0.0.1:5173/documents/upload", { waitUntil: "networkidle" });
await page.setInputFiles('input[type="file"]', `${CORPUS}/incident-report-2025-040-scanned.pdf`);
await page.selectOption("#document-type", "incident_report");
await page.click("button[type=submit]");
await page.waitForURL(/\/documents\/[0-9a-f-]{36}$/, { timeout: 30000 });
await page.waitForTimeout(3000);
await page.screenshot({ path: "/tmp/aegis-run/ocr-after.png", fullPage: true });

const text = await page.locator("pre").first().innerText();
console.log("EXTRACTED:" + JSON.stringify(text.replace(/\s+/g, " ").trim()));
console.log("ERRORS:" + JSON.stringify(errors));
await browser.close();
