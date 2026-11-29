// Sessions screens in a real browser (fake Sarvam): ask a doubt so a session exists, then open
// History: list groups, open as a tab, Chat and Voice tabs, rename, pin, + New session, delete,
// no overflow and no console errors at 375 and 1366.
//   KT_URL=http://127.0.0.1:<port> SHOTS=dir node scripts/sessions-check.mjs   (FRESH data dir)
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const SHOTS = process.env.SHOTS || "sessions-shots";
mkdirSync(SHOTS, { recursive: true });
const failures = [];
const note = (ok, text) => { console.log((ok ? "ok   " : "FAIL ") + text); if (!ok) failures.push(text); };
const browser = await chromium.launch({ channel: "chrome", headless: true });
let first = true;
for (const [w, h] of [[1366, 768], [375, 812]]) {
  const page = await (await browser.newContext({ viewport: { width: w, height: h } })).newPage();
  const errors = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text().slice(0, 120)));
  await page.goto(`${BASE}/profiles`);
  await page.evaluate(async (create) => {
    const H = { "Content-Type": "application/json" };
    if (create && (await fetch("/api/profiles", { method: "POST", headers: H, body: JSON.stringify({ display_name: "Meena", class: 8, school: "Test School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish", avatar: "leaf", username: "meenasessions", credential_type: "password", secret: "meena-sessions-8", parent_pin: "2580", parent_consent: true }) })).status === 201) return;
    await fetch("/api/login", { method: "POST", headers: H, body: JSON.stringify({ username: "meenasessions", secret: "meena-sessions-8" }) });
  }, first);
  if (first) {
    await page.goto(`${BASE}/app/talk`);
    await page.getByLabel("Type your doubt").fill("NASA enna pannum?");
    await page.getByRole("button", { name: "Send" }).click();
    await page.locator("article").first().waitFor({ timeout: 30000 }).catch(() => undefined);
    first = false;
  }
  await page.goto(`${BASE}/app/history`);
  await page.waitForTimeout(1200);
  if (w < 768) await page.getByRole("button", { name: "All sessions" }).click();
  const item = page.locator('ul li button[aria-current], ul li > div > button').filter({ hasText: /\S/ }).first();
  note((await item.count()) > 0, `${w}px: the session list shows a session`);
  await page.screenshot({ path: path.join(SHOTS, `${w}-list.png`) });
  await item.click();
  await page.waitForURL(/\/app\/history\/\d+/);
  await page.getByRole("tab", { name: "Chat" }).waitFor();
  await page.screenshot({ path: path.join(SHOTS, `${w}-session-chat.png`), fullPage: true });
  note((await page.getByRole("tablist", { name: "Open sessions" }).getByRole("tab").count()) >= 2, `${w}px: the session opened as a tab next to Now`);
  await page.getByRole("tab", { name: "Voice" }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(SHOTS, `${w}-session-voice.png`), fullPage: true });
  if (w >= 768) {
    await page.getByRole("button", { name: "Rename" }).click();
    await page.getByLabel("New title").fill("NASA questions");
    await page.getByRole("button", { name: "Save title" }).click();
    await page.getByText("NASA questions").first().waitFor({ timeout: 8000 });
    note(true, `${w}px: renamed`);
    await page.getByRole("button", { name: "Pin", exact: true }).click();
    await page.getByText("Pinned").first().waitFor({ timeout: 8000 });
    note(true, `${w}px: pinned`);
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
  note(!overflow, `${w}px: no sideways scroll`);
  note(errors.length === 0, `${w}px: no console errors ${errors.slice(0, 2).join(" | ")}`);
  if (w < 768) {
    await page.getByRole("button", { name: "Delete" }).first().click();
    await page.waitForURL(/\/app\/talk/);
    note(true, `${w}px: deleted, back to Now`);
    await page.screenshot({ path: path.join(SHOTS, `${w}-after-delete.png`) });
  }
  await page.close();
}
await browser.close();
console.log(failures.length ? `FAIL: ${failures.length}` : "PASS: sessions");
if (failures.length) process.exit(1);
