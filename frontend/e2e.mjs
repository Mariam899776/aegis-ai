import { chromium } from "playwright";

const CORPUS = "/downloads/aegis-ai/sample_data/corpus";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
const errors = [];
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
page.on("pageerror", (e) => errors.push(String(e)));

const email = `owner-${Date.now()}@example.com`;
await page.goto("http://127.0.0.1:5173/register", { waitUntil: "networkidle" });
await page.fill("#organization_name", "Northwind Industrial Group");
await page.fill("#full_name", "Mariam Shebl");
await page.fill("#email", email);
await page.fill("#password", "correct-horse-battery-9");
await page.click("button[type=submit]");
await page.waitForURL("http://127.0.0.1:5173/", { timeout: 20000 });

const files = [
  ["contract-alnoor-logistics-2025.pdf", "contract"],
  ["supplier-report-alnoor-q3-2025.docx", "supplier_report"],
  ["financial-summary-2025-q3.xlsx", "financial_report"],
  ["incident-report-2025-040-scanned.pdf", "incident_report"],
];

for (const [name, type] of files) {
  await page.goto("http://127.0.0.1:5173/documents/upload", { waitUntil: "networkidle" });
  await page.setInputFiles('input[type="file"]', `${CORPUS}/${name}`);
  await page.selectOption("#document-type", type);
  await page.click("button[type=submit]");
  await page.waitForURL(/\/documents\/[0-9a-f-]{36}$/, { timeout: 30000 });
  await page.waitForTimeout(2500);
}

await page.goto("http://127.0.0.1:5173/documents", { waitUntil: "networkidle" });
await page.waitForTimeout(1500);
await page.screenshot({ path: "/tmp/aegis-run/m3-documents.png", fullPage: true });

const rows = await page.locator("tbody tr").count();
const statuses = await page.locator("tbody tr td:nth-child(3)").allInnerTexts();
console.log("ROWS:" + rows + " STATUSES:" + JSON.stringify(statuses));

await page.goto("http://127.0.0.1:5173/processing", { waitUntil: "networkidle" });
await page.waitForTimeout(1200);
await page.screenshot({ path: "/tmp/aegis-run/m3-processing.png", fullPage: true });

// Open the scanned PDF detail: it should show OCR text.
await page.locator("tbody tr a").first().click().catch(() => {});
await page.waitForTimeout(1000);
await page.goto("http://127.0.0.1:5173/documents", { waitUntil: "networkidle" });
const link = page.locator('tbody tr a', { hasText: "incident-report-2025-040-scanned" });
if (await link.count()) {
  await link.first().click();
} else {
  await page.locator("tbody tr a").first().click();
}
await page.waitForTimeout(2000);
await page.screenshot({ path: "/tmp/aegis-run/m3-detail.png", fullPage: true });
const bodyText = await page.locator("body").innerText();
console.log("OCR_TEXT_PRESENT:" + bodyText.toLowerCase().includes("racking"));
console.log("CONSOLE_ERRORS:" + JSON.stringify(errors));
await browser.close();
