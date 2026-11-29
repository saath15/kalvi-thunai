// The conversation thread in a real browser: sign up a Class 8 test student, type a doubt (answer
// card), then tap the mic and talk with Chrome's fake microphone. Saves screenshots per width.
// Use with the local fake Sarvam server (no real calls):
//   KT_URL=http://127.0.0.1:<port> SHOTS=dir node scripts/chat-check.mjs
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const SHOTS = process.env.SHOTS || "chat-shots";
const WIDTHS = (process.env.WIDTHS || "1366x768,375x812").split(",").map((s) => s.split("x").map(Number));
mkdirSync(SHOTS, { recursive: true });

const browser = await chromium.launch({ channel: "chrome", headless: true, args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] });
const report = {};
let first = true;
for (const [w, h] of WIDTHS) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, permissions: ["microphone"] });
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  const tag = `${w}`;
  await page.goto(`${BASE}/profiles`);
  if (first) {
    const st = await page.evaluate(async () => (await fetch("/api/profiles", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
      display_name: "Meena", class: 8, school: "Government High School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish",
      avatar: "leaf", username: "meenachat", credential_type: "password", secret: "meena-pass-8", parent_pin: "2580", parent_consent: true,
    }) })).status);
    if (st === 409) await page.evaluate(async () => fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: "meenachat", secret: "meena-pass-8" }) }));
    else if (st !== 201) throw new Error("sign-up " + st);
    first = false;
  } else {
    await page.evaluate(async () => fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: "meenachat", secret: "meena-pass-8" }) }));
  }
  await page.goto(`${BASE}/app/learn`);
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(SHOTS, `${tag}-home.png`) });
  await page.goto(`${BASE}/app/talk`);
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(SHOTS, `${tag}-chat-empty.png`) });
  const input = page.getByLabel("Type your doubt");
  await input.fill("NASA enna pannum?");
  await page.getByRole("button", { name: "Send" }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(SHOTS, `${tag}-chat-typing.png`) });
  await page.locator("article").first().waitFor({ timeout: 30000 }).catch(() => undefined);
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(SHOTS, `${tag}-chat-card.png`) });
  await page.getByRole("button", { name: "Talk" }).first().click();
  await page.waitForTimeout(9000);
  await page.screenshot({ path: path.join(SHOTS, `${tag}-chat-talk.png`) });
  const bubbles = await page.locator('section[aria-label="Conversation with Thunai"] li').count();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
  report[tag] = { bubbles, overflow, errors: errors.slice(0, 5) };
  await ctx.close();
}
await browser.close();
writeFileSync(path.join(SHOTS, "report.json"), JSON.stringify(report, null, 1));
console.log(JSON.stringify(report, null, 1));
