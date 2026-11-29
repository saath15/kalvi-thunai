// On a laptop the app must fill the screen: at 1366 and 1920 px every signed-in page uses at least
// 85% of the width beside the menu, and the signed-out pages span the whole window.
//   KT_URL=http://127.0.0.1:PORT SHOTS=dir node scripts/check-width.mjs
// Needs a FRESH data dir. Test values only: an invented student for a throwaway local database.
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:8791";
const SHOTS = process.env.SHOTS || "";
const WIDTHS = [[1366, 768], [1920, 1080]];
const MIN = 0.85;
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

const failures = [];
const browser = await chromium.launch({ channel: "chrome", headless: true });
let signedUp = false;
for (const [width, height] of WIDTHS) {
  const ctx = await browser.newContext({ viewport: { width, height } });
  const page = await ctx.newPage();
  const visit = async (route) => {
    await page.goto(`${BASE}${route}`);
    await page.waitForTimeout(1300);
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${width}${route.replaceAll("/", "-")}.png`) });
  };
  const check = (route, label, share) => {
    const line = `${width}px ${route}: ${label} ${(share * 100).toFixed(0)}%`;
    console.log((share >= MIN ? "ok   " : "FAIL ") + line);
    if (share < MIN) failures.push(line);
  };
  const spanOf = (selector) => page.evaluate((sel) => {
    const el = document.querySelector(sel);
    return el ? el.getBoundingClientRect().width : 0;
  }, selector);

  await visit("/profiles");
  await visit("/signup");
  check("/signup", "the two panels span", (await spanOf("#root aside + div") + await spanOf("#root aside")) / width);

  const status = await page.evaluate(async (first) => {
    const body = first
      ? { display_name: "Width Check", class: 8, school: "Test School", board: "TN_STATE_BOARD", medium: "english",
          talk_language: "tanglish", avatar: "leaf", username: "widthcheck", credential_type: "password",
          secret: "width-check-secret", parent_pin: "9051", parent_consent: true }
      : { username: "widthcheck", secret: "width-check-secret" };
    const r = await fetch(first ? "/api/profiles" : "/api/login",
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return r.status;
  }, !signedUp);
  if (status !== 200 && status !== 201) throw new Error(`sign in failed with ${status}`);
  signedUp = true;

  for (const route of ["/app/home", "/app/doubt", "/app/progress", "/app/reports", "/app/settings"]) {
    await visit(route);
    const side = await spanOf('aside[aria-label="Menu"]');
    check(route, "content uses", (await spanOf("main > div.grid")) / (width - side));
  }
  await ctx.close();
}
await browser.close();
if (failures.length) {
  console.error(`${failures.length} page(s) leave the laptop screen half empty`);
  process.exit(1);
}
console.log("every page fills the laptop screen");
