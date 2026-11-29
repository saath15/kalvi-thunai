// Tap-to-first-audio for Talk, and tap-to-first-audio plus tap-to-first-story-line for a lesson,
// 10 runs each, p50 reported (fake Sarvam; the opening clips come from GET /api/clips/{name}).
//   KT_URL=http://127.0.0.1:<port> node scripts/clips-timing.mjs   (FRESH data dir)
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const RUNS = Number(process.env.RUNS || 10);
const browser = await chromium.launch({ channel: "chrome", headless: true, args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] });
const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, permissions: ["microphone"] });
await ctx.addInitScript(() => {
  const seen = (window.__t = { sources: [], story: null });
  const make = AudioContext.prototype.createBufferSource;
  AudioContext.prototype.createBufferSource = function () {
    const node = make.call(this);
    const start = node.start.bind(node);
    node.start = (...a) => (seen.sources.push(performance.now()), start(...a));
    return node;
  };
  const Real = window.WebSocket;
  window.WebSocket = class extends Real {
    constructor(...a) {
      super(...a);
      this.addEventListener("message", (e) => {
        if (typeof e.data === "string" && e.data.includes('"lesson.story"') && seen.story === null) seen.story = performance.now();
      });
    }
  };
});
const page = await ctx.newPage();
const errors = [];
page.on("console", (m) => m.type() === "error" && errors.push(m.text().slice(0, 140)));
await page.goto(`${BASE}/profiles`);
const st = await page.evaluate(async () => (await fetch("/api/profiles", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ display_name: "Timing Check", class: 8, school: "Test School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish", avatar: "leaf", username: "timingcheck", credential_type: "password", secret: "timing-check-8", parent_pin: "2580", parent_consent: true }) })).status);
if (st !== 201) throw new Error("sign-up " + st);

const p50 = (xs) => { const s = xs.filter((x) => x != null).sort((a, b) => a - b); return s.length ? s[Math.floor((s.length - 1) / 2)] : null; };
const mark = () => page.evaluate(() => { window.__t.sources = []; window.__t.story = null; window.__tap = performance.now(); });
const firstAudio = () => page.evaluate(() => (window.__t.sources.length ? Math.round(window.__t.sources[0] - window.__tap) : null));

const talk = [];
for (let i = 0; i < RUNS; i++) {
  await page.goto(`${BASE}/app/talk`);
  await page.waitForTimeout(1800); // clips prefetch after sign-in
  await mark();
  await page.getByRole("button", { name: "Talk", exact: true }).first().click();
  await page.waitForTimeout(2500);
  talk.push(await firstAudio());
}
const lessonAudio = [];
const lessonStory = [];
for (let i = 0; i < RUNS; i++) {
  await page.goto(`${BASE}/app/lessons`);
  await page.getByLabel("Find a topic").fill("NASA");
  await page.waitForTimeout(1200);
  await mark();
  await page.locator("button", { hasText: "NASA" }).first().click();
  await page.waitForTimeout(6000);
  lessonAudio.push(await firstAudio());
  lessonStory.push(await page.evaluate(() => (window.__t.story ? Math.round(window.__t.story - window.__tap) : null)));
}
await browser.close();
console.log(`Talk tap to first audio, ms: ${talk.join(", ")}  p50 ${p50(talk)}`);
console.log(`Lesson tap to first audio, ms: ${lessonAudio.join(", ")}  p50 ${p50(lessonAudio)}`);
console.log(`Lesson tap to first story line, ms: ${lessonStory.join(", ")}  p50 ${p50(lessonStory)}`);
console.log(`console errors: ${errors.length} ${[...new Set(errors)].slice(0, 3).join(" | ")}`);
