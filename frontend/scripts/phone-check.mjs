// Phone layout at 390 px: no page header squeezed into a narrow column, and at the bottom of every
// page nothing is hidden under the floating bottom bar.
//   KT_URL=http://127.0.0.1:PORT node scripts/phone-check.mjs      (fresh data dir; test values only)
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:8791";
const SHOTS = process.env.SHOTS || "";
if (SHOTS) mkdirSync(SHOTS, { recursive: true });
let bad = 0;
const note = (ok, text) => {
  console.log((ok ? "ok   " : "FAIL ") + text);
  if (!ok) bad += 1;
};
const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await (await browser.newContext({ viewport: { width: 390, height: 780 }, isMobile: true, hasTouch: true })).newPage();
await page.goto(`${BASE}/profiles`);
const status = await page.evaluate(async () => {
  const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
  await post("/api/evaluation/adult", { confirm: true });
  const r = await post("/api/profiles", { display_name: "Samyuktha Raman", class: 9, medium: "english", talk_language: "english", username: "phone" + (Date.now() % 100000), credential_type: "password", secret: "phone-pass-99", parent_pin: "9051", parent_consent: true });
  await post("/api/todos", { kind: "exam", title: "A rather long science unit test title for the phone", due: new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10) });
  await post("/api/notes", { title: "A note with a long title that has to wrap on a phone screen", text: "Pressure is force on one unit of area.", source: "own" });
  return r.status;
});
if (status !== 201) throw new Error(`sign-up failed with ${status}`);

const pages = ["home", "talk", "lessons", "todos", "coach", "history", "notes", "reports", "settings", "progress", "revise", "exercises", "doubt"];
for (const name of pages) {
  await page.goto(`${BASE}/app/${name}`);
  await page.locator("main").waitFor({ timeout: 15000 });
  await page.waitForLoadState("networkidle").catch(() => undefined);
  await page.waitForTimeout(900);
  const heads = await page.evaluate(() =>
    [...document.querySelectorAll("main h1, main h2")].filter((h) => h.getBoundingClientRect().width > 0).map((h) => {
      const r = h.getBoundingClientRect();
      const line = parseFloat(getComputedStyle(h).lineHeight) || 28;
      const words = (h.textContent || "").trim().split(/\s+/).length;
      return { text: (h.textContent || "").trim().slice(0, 40), squeezed: words > 1 && r.height > line * 1.8 && r.width < 170, wide: r.right > innerWidth + 1 };
    }),
  );
  const squeezed = heads.filter((h) => h.squeezed || h.wide);
  note(!squeezed.length, `${name}: headers read across the phone ${squeezed.map((h) => `"${h.text}"`).join(", ")}`);
  const sideways = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  note(sideways <= 1, `${name}: no sideways scroll (${sideways}px)`);
  if (name === "talk" || name === "doubt") continue;
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await page.waitForTimeout(500);
  const hidden = await page.evaluate(() => {
    const bar = [...document.querySelectorAll("[data-dock]")].find((d) => d.getBoundingClientRect().height > 0 && getComputedStyle(d).position === "fixed");
    if (!bar) return { none: true };
    const top = bar.getBoundingClientRect().top;
    const under = [...document.querySelectorAll("main p, main h1, main h2, main h3, main button, main a, main li, main svg, main figcaption")].filter((e) => {
      const r = e.getBoundingClientRect();
      return r.height > 0 && r.width > 0 && r.bottom > top + 2 && r.top < innerHeight && !bar.contains(e);
    });
    return { under: under.slice(0, 3).map((e) => `${e.tagName}:${(e.textContent || "").trim().slice(0, 30)}`) };
  });
  note(hidden.under && !hidden.under.length, `${name}: at the bottom nothing hides under the bar ${hidden.none ? "(no bar found)" : hidden.under.join(" | ")}`);
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `phone-${name}.png`), fullPage: false });
}
await browser.close();
console.log(bad ? `FAIL: ${bad}` : "PASS: Phone layout");
process.exit(bad ? 1 : 0);
