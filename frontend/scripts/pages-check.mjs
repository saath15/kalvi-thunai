// Every student page at 375, 1366 and 1920 px: screenshot, no horizontal overflow, no CSP errors.
// Asks one typed doubt first so History has a real session (use the local fake Sarvam).
//   KT_URL=http://127.0.0.1:<port> SHOTS=dir node scripts/pages-check.mjs   (FRESH data dir)
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const SHOTS = process.env.SHOTS || "pages-shots";
mkdirSync(SHOTS, { recursive: true });
const PAGES = ["home", "talk", "lessons", "exercises", "revise", "todos", "coach", "history", "notes", "reports", "settings", "help"];
const browser = await chromium.launch({ channel: "chrome", headless: true });
const out = [];
let first = true;
for (const [w, h] of [[375, 812], [1366, 768], [1920, 1080]]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } });
  const page = await ctx.newPage();
  const csp = [];
  const consoleErrors = [];
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    if (/Content Security Policy/i.test(m.text())) csp.push(m.text());
    else consoleErrors.push(`${page.url().replace(BASE, "")}: ${m.text().slice(0, 140)}`);
  });
  await page.goto(`${BASE}/profiles`);
  await page.evaluate(async (create) => {
    const H = { "Content-Type": "application/json" };
    if (create) await fetch("/api/profiles", { method: "POST", headers: H, body: JSON.stringify({ display_name: "Meena", class: 8, school: "Government High School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish", avatar: "leaf", username: "meenapages", credential_type: "password", secret: "meena-pass-8", parent_pin: "2580", parent_consent: true }) });
    else await fetch("/api/login", { method: "POST", headers: H, body: JSON.stringify({ username: "meenapages", secret: "meena-pass-8" }) });
  }, first);
  if (first) {
    await page.goto(`${BASE}/app/talk`);
    await page.getByLabel("Type your doubt").fill("NASA enna pannum?");
    await page.getByRole("button", { name: "Send" }).click();
    await page.locator("article").first().waitFor({ timeout: 30000 }).catch(() => undefined);
    // Save the answer to notes, then use To-dos for real: add, tick, delete.
    const save = page.getByRole("button", { name: "Save to notes" }).first();
    if (await save.count()) { await save.click(); await page.waitForTimeout(600); }
    await page.goto(`${BASE}/app/todos`);
    await page.getByLabel("New to-do").fill("Exercise 2, page 14");
    await page.getByRole("button", { name: "Add" }).click();
    await page.getByText("Exercise 2, page 14").first().waitFor({ timeout: 8000 });
    await page.getByRole("button", { name: "Mark done" }).first().click();
    await page.getByRole("button", { name: "Mark not done" }).first().waitFor({ timeout: 8000 });
    await page.getByRole("button", { name: "Delete" }).first().click();
    await page.waitForTimeout(800);
    const left = await page.getByText("Exercise 2, page 14").count();
    out.push({ w, p: "todos add/tick/delete", errors: left ? 1 : 0 });
    await page.goto(`${BASE}/app/notes`);
    await page.waitForTimeout(800);
    const notes = await page.locator("article").count();
    out.push({ w, p: `notes saved: ${notes}`, errors: notes ? 0 : 1 });
    first = false;
  }
  for (const p of PAGES) {
    await page.goto(`${BASE}/app/${p}`);
    await page.waitForTimeout(900);
    const o = await page.evaluate(() => ({ overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1, ratio: +(document.documentElement.scrollHeight / innerHeight).toFixed(2) }));
    await page.screenshot({ path: path.join(SHOTS, `${w}-${p}.png`) });
    out.push({ w, p, ...o });
  }
  const firstSession = await page.evaluate(async () => (await (await fetch("/api/history?limit=1")).json()).sessions?.[0]?.id ?? null);
  if (firstSession) {
    await page.goto(`${BASE}/app/history/${firstSession}`);
    await page.waitForTimeout(900);
    await page.screenshot({ path: path.join(SHOTS, `${w}-history-detail.png`) });
    out.push({ w, p: "history/:id", overflow: await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1) });
  }
  out.push({ w, p: "csp", errors: csp.length });
  out.push({ w, p: `console errors${consoleErrors.length ? ": " + [...new Set(consoleErrors)].slice(0, 4).join(" | ") : ""}`, errors: consoleErrors.length });
  await ctx.close();
}
await browser.close();
writeFileSync(path.join(SHOTS, "pages-report.json"), JSON.stringify(out, null, 1));
const bad = out.filter((x) => x.overflow || x.errors);
for (const x of out) console.log(x.w, x.p, x.overflow ? "OVERFLOW" : "", x.ratio ?? "", x.errors ? `csp ${x.errors}` : "");
console.log(bad.length ? `FAIL: ${bad.length}` : "PASS: no overflow, no CSP errors");
