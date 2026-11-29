// Home overview proof (bento): screenshots at 375, 1366 and 1920 px for a Class 9 and a Class 8 student,
// the Home scroll height at 1366x768 (must be 1.0, no page scroll, on a laptop), the number of
// clickable controls on the laptop main screen, and no horizontal overflow.
//   KT_URL=http://127.0.0.1:<port> SHOTS=dir node scripts/home-check.mjs   (FRESH data dir)
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const SHOTS = process.env.SHOTS || "home-shots";
mkdirSync(SHOTS, { recursive: true });
const STUDENTS = [
  { name: "Kavya", cls: 9, user: "kavyahome", secret: "kavya-pass-9" },
  { name: "Meena", cls: 8, user: "meenahome", secret: "meena-pass-8" },
];
const browser = await chromium.launch({ channel: "chrome", headless: true });
const out = {};
let made = false;
for (const s of STUDENTS) {
  for (const [w, h] of [[375, 812], [1366, 768], [1920, 1080]]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h } });
    const page = await ctx.newPage();
    const errors = [];
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
    await page.goto(`${BASE}/profiles`);
    const status = await page.evaluate(async ({ s, create }) => {
      if (create) {
        const r = await fetch("/api/profiles", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
          display_name: s.name, class: s.cls, school: "Government High School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish",
          avatar: "leaf", username: s.user, credential_type: "password", secret: s.secret, parent_pin: "2580", parent_consent: true }) });
        if (r.status === 201) return 201;
      }
      return (await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: s.user, secret: s.secret }) })).status;
    }, { s, create: !out[`${s.cls}-375`] });
    made = made || status === 201;
    await page.goto(`${BASE}/app/home`);
    await page.getByRole("heading", { name: "Chapters" }).waitFor();
    await page.waitForTimeout(800);
    const tag = `class${s.cls}-${w}`;
    await page.screenshot({ path: path.join(SHOTS, `${tag}-home.png`) });
    await page.screenshot({ path: path.join(SHOTS, `${tag}-home-full.png`), fullPage: true });
    const m = await page.evaluate(() => {
      const vw = document.documentElement.clientWidth;
      const doc = document.documentElement.scrollHeight;
      const vis = (el) => { const r = el.getBoundingClientRect(); const st = getComputedStyle(el); return r.width > 0 && r.height > 0 && st.visibility !== "hidden" && r.top < innerHeight && r.bottom > 0; };
      const controls = [...document.querySelectorAll("button, a[href], input, select, textarea, [role=radio]")].filter((el) => !el.disabled && vis(el));
      const wide = [...document.querySelectorAll("body *")].filter((el) => el.getBoundingClientRect().right > vw + 1).slice(-3).map((el) => `${el.tagName}.${String(el.className).slice(0, 50)}`);
      return { wide, scrollHeight: doc, viewport: innerHeight, ratio: +(doc / innerHeight).toFixed(2), overflow: document.documentElement.scrollWidth > vw + 1, controlsInView: controls.length, controls: controls.map((c) => (c.getAttribute("aria-label") || c.textContent || c.tagName).trim().slice(0, 28)) };
    });
    out[`${s.cls}-${w}`] = { ...m, errors: errors.slice(0, 3) };
    if (w < 1200) {
      await page.goto(`${BASE}/app/talk`);
      await page.waitForTimeout(600);
      await page.screenshot({ path: path.join(SHOTS, `${tag}-chat.png`) });
    }
    await ctx.close();
  }
}
await browser.close();
writeFileSync(path.join(SHOTS, "home-report.json"), JSON.stringify(out, null, 1));
for (const [k, v] of Object.entries(out)) console.log(k, `ratio ${v.ratio}`, `overflow ${v.overflow}`, `controls-in-view ${v.controlsInView}`, v.overflow ? v.wide.join(" | ") : "", v.errors.length ? `errors ${v.errors.length}` : "");
const c9 = out["9-1366"];
console.log(c9.ratio <= 1.0 ? `PASS: Class 9 Home at 1366x768 is ${c9.ratio}x the viewport` : `FAIL: Class 9 Home at 1366x768 is ${c9.ratio}x the viewport`);
