// Both themes on the main pages, with a real new account: screenshots, and a check that no big light
// block is left in the dark theme.
//   KT_URL=http://127.0.0.1:<port> SHOTS=dir node scripts/theme-shots.mjs   (KT_EVALUATION=1 KT_DEMO_FAMILIES=1)
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const SHOTS = process.env.SHOTS || "theme-shots";
mkdirSync(SHOTS, { recursive: true });
const failures = [];
const note = (ok, text) => { console.log((ok ? "ok   " : "FAIL ") + text); if (!ok) failures.push(text); };
const browser = await chromium.launch({ channel: "chrome", headless: true });
const PAGES = ["/app/home", "/app/lessons", "/app/talk", "/app/doubt", "/app/exercises", "/app/revise", "/app/progress", "/app/reports", "/app/todos", "/app/coach", "/app/notes", "/app/history", "/app/settings"];

for (const [theme, w, h] of [["dark", 1366, 768], ["dark", 390, 844], ["light", 1366, 768]]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: theme });
  const page = await ctx.newPage();
  await page.goto(`${BASE}/signin`);
  await page.getByLabel("I am 18 or older").check();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Your username").waitFor();
  await page.screenshot({ path: path.join(SHOTS, `signin-${theme}-${w}.png`) });
  await page.evaluate(async ([t, n]) => {
    const H = { "Content-Type": "application/json" };
    await fetch("/api/profiles", { method: "POST", headers: H, body: JSON.stringify({ display_name: "Meena", class: 9, medium: "english", username: `meena${n}${t}`, credential_type: "password", secret: "meena-pass-9", parent_consent: true }) });
    await fetch("/api/me", { method: "PATCH", headers: H, body: JSON.stringify({ theme: t }) });
  }, [theme, w]);
  for (const to of PAGES) {
    await page.goto(`${BASE}${to}`);
    await page.locator("main").waitFor({ timeout: 15000 }).catch(() => undefined);
    await page.waitForLoadState("networkidle").catch(() => undefined);
    await page.waitForTimeout(600);
    await page.screenshot({ path: path.join(SHOTS, `${to.split("/").pop()}-${theme}-${w}.png`) });
    if (theme !== "dark") continue;
    const light = await page.evaluate(() => {
      const out = [];
      for (const el of document.querySelectorAll("body *")) {
        const r = el.getBoundingClientRect();
        if (r.width * r.height < 5000 || el.closest("img,svg")) continue;
        const m = getComputedStyle(el).backgroundColor.match(/rgba?\(([^)]+)\)/);
        if (!m) continue;
        const [R, G, B, A = 1] = m[1].split(",").map(Number);
        if (A > 0.6 && (0.2126 * R + 0.7152 * G + 0.0722 * B) > 200) out.push(`${el.tagName.toLowerCase()}.${String(el.className).slice(0, 50)}`);
      }
      return out.slice(0, 4);
    });
    note(light.length === 0, `${theme} ${w}px ${to}: no light block ${light.join(" | ")}`);
  }
  await ctx.close();
}
await browser.close();
console.log(failures.length ? `${failures.length} FAILED` : "theme checks passed");
process.exit(failures.length ? 1 : 0);
