// Opens the real app in headless Chrome and fails on any Content-Security-Policy violation:
//   KT_URL=http://127.0.0.1:8791 node scripts/csp-check.mjs
// Needs a FRESH data dir (no family yet). Uses installed Chrome via playwright-core.
// Test values only: an invented student and PINs for a throwaway local database.
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:8791";
const WIDTHS = [375, 1366];
const violations = [];

const browser = await chromium.launch({ channel: "chrome", headless: true });
let signedUp = false;
for (const width of WIDTHS) {
  const ctx = await browser.newContext({ viewport: { width, height: 800 } });
  const page = await ctx.newPage();
  let where = "";
  await page.exposeFunction("__reportCsp", (v) => violations.push(`${width}px ${where}: ${v}`));
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (e) =>
      window.__reportCsp(`${e.effectiveDirective} blocked ${e.blockedURI} (${e.sourceFile}:${e.lineNumber})`));
  });
  page.on("console", (m) => {
    if (m.text().includes("Content Security Policy") || (m.type() === "error" && /worklet|blob:/i.test(m.text())))
      violations.push(`${width}px ${where}: ${m.text().slice(0, 200)}`);
  });
  const visit = async (path, wait = 1200) => {
    where = path;
    await page.goto(`${BASE}${path}`);
    await page.waitForTimeout(wait);
    console.log(`visited ${width}px ${path}`);
  };

  await visit("/", 2500); // splash
  await visit("/profiles");
  const status = await page.evaluate(async (first) => {
    const path = first ? "/api/profiles" : "/api/login";
    const body = first
      ? { display_name: "Check Child", class: 8, school: "Test School", board: "TN_STATE_BOARD", medium: "english",
          talk_language: "tanglish", avatar: "leaf", username: "cspcheck", credential_type: "password",
          secret: "csp-check-secret", parent_pin: "9051", parent_consent: true }
      : { username: "cspcheck", secret: "csp-check-secret" };
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return r.status;
  }, !signedUp);
  if (status !== 200 && status !== 201) throw new Error(`sign in failed with ${status}`);
  signedUp = true;

  await visit("/app/home", 2000);
  const menu = page.getByRole("button", { name: "Open menu" });
  if (await menu.isVisible().catch(() => false)) {
    where = "/app/learn drawer";
    await menu.click(); // a dialog: the scroll lock adds a <style> tag
    await page.waitForTimeout(900);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(400);
  }
  const card = page.locator("[data-topic-card]").first();
  if (await card.isVisible().catch(() => false)) {
    where = "/app/learn topic sheet";
    await card.click();
    await page.waitForTimeout(900);
    await page.keyboard.press("Escape");
  }
  await visit("/app/settings");
  await visit("/app/reports");
  await ctx.close();
}
await browser.close();

if (violations.length) {
  console.error(`${violations.length} Content-Security-Policy violation(s):`);
  for (const v of [...new Set(violations)]) console.error("  " + v);
  process.exit(1);
}
console.log("no Content-Security-Policy violations");
