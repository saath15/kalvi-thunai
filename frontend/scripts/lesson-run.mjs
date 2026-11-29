// Runs a real lesson through the UI on a real topic and saves screenshots plus the lesson.*
// events the page received. Needs a fresh family (it signs up a Class 8 test student).
//   KT_URL=http://127.0.0.1:8010 SHOTS=dir KT_TOPIC=c8-8.3 node scripts/lesson-run.mjs
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:8010";
const SHOTS = process.env.SHOTS || "lesson-shots";
const TOPIC = process.env.KT_TOPIC || "c8-8.3";
const WIDTH = Number(process.env.KT_WIDTH || 375);
const HEIGHT = Number(process.env.KT_HEIGHT || 812);
const SECONDS = Number(process.env.KT_SECONDS || 40);
mkdirSync(SHOTS, { recursive: true });

const browser = await chromium.launch({ channel: "chrome", headless: true, args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] });
const ctx = await browser.newContext({ viewport: { width: WIDTH, height: HEIGHT }, permissions: ["microphone"] });
const page = await ctx.newPage();
const events = [];
page.on("websocket", (ws) => {
  ws.on("framereceived", (f) => {
    if (typeof f.payload !== "string") return;
    try {
      const m = JSON.parse(f.payload);
      events.push({ t: Date.now(), ...m });
    } catch {
      /* ignore */
    }
  });
});
page.on("pageerror", (e) => console.error("page error:", e.message));

// Sign up a Class 8 test student through the API from the page (same origin, real backend).
await page.goto(`${BASE}/profiles`);
const r = await page.evaluate(async () => {
  const fam = await (await fetch("/api/family")).json();
  const body = {
    display_name: "Meena", class: 8, school: "Government High School", board: "TN_STATE_BOARD", medium: "english",
    talk_language: "tanglish", avatar: "leaf", username: `meena${Math.floor(Math.random() * 9000 + 1000)}`,
    credential_type: "password", secret: "meena-pass-8", parent_pin: "2580", parent_consent: true,
  };
  const res = await fetch("/api/profiles", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  return { status: res.status, fam };
});
if (r.status !== 201) throw new Error(`sign-up failed: ${r.status}`);

await page.goto(`${BASE}/app/lessons`);
await page.getByLabel("Find a topic").waitFor();
await page.screenshot({ path: path.join(SHOTS, `lessons-${WIDTH}.png`) });
const title = await page.evaluate(async (id) => (await (await fetch(`/api/topics?class=8`)).json()).topics.find((x) => x.id === id)?.title_en, TOPIC);
await page.getByLabel("Find a topic").fill(title.split(" ")[0]);
await page.locator("button", { hasText: title }).first().click();
await page.waitForURL(/\/app\/lesson/);

let n = 0;
const t0 = Date.now();
let lastStep = "";
let teachAt = 0;
let tapped = false;
while (Date.now() - t0 < SECONDS * 1000) {
  await page.waitForTimeout(2000);
  const step = [...events].reverse().find((e) => e.type === "lesson.state")?.step ?? "";
  const done = events.some((e) => e.type === "lesson.done" || e.type === "lesson.error");
  if (step !== lastStep || n % 5 === 0) await page.screenshot({ path: path.join(SHOTS, `lesson-${WIDTH}-${String(n).padStart(2, "0")}-${step || "start"}.png`) });
  if (step === "teach" && !teachAt) teachAt = Date.now();
  if (teachAt && !tapped && Date.now() - teachAt > 10000) {
    const done = page.getByRole("button", { name: /I'm done/ });
    if (await done.count()) { await page.screenshot({ path: path.join(SHOTS, `lesson-${WIDTH}-teach.png`) }); await done.first().click(); tapped = true; }
  }
  lastStep = step;
  n++;
  if (done) break;
}
await page.screenshot({ path: path.join(SHOTS, `lesson-${WIDTH}-final.png`), fullPage: true });
writeFileSync(path.join(SHOTS, `events-${WIDTH}.json`), JSON.stringify(events.map(({ t, ...e }) => ({ dt: t - t0, ...e })), null, 1));
const types = events.map((e) => e.type);
console.log("lesson events:", [...new Set(types)].join(", "));
console.log("steps:", events.filter((e) => e.type === "lesson.state").map((e) => e.step).join(" > "));
await browser.close();
