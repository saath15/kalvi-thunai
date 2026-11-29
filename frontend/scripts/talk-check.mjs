// The open conversation in a real browser, with a recorded voice as the microphone: sign up, tap the
// mic, hear the hello, then every thing said gets a spoken reply. Prints the delay for each.
//   KT_URL=... KT_WAV=speech-then-silence.wav [TURNS=2] node scripts/talk-check.mjs
// Needs a FRESH data dir and a server with a speech key (real or the local stand-in).
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:8791";
const WAV = process.env.KT_WAV;
const TURNS = Number(process.env.TURNS || 2);
const LIMIT_MS = Number(process.env.LIMIT_MS || 2500);
const args = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
  "--autoplay-policy=no-user-gesture-required"];
if (WAV) args.push(`--use-file-for-fake-audio-capture=${WAV}`);
const browser = await chromium.launch({ channel: "chrome", headless: true, args });
const page = await (await browser.newContext({ viewport: { width: 1366, height: 800 }, permissions: ["microphone"] })).newPage();
await page.addInitScript(() => {
  const seen = (window.__t = { events: [] });
  const Real = window.WebSocket;
  window.WebSocket = class extends Real {
    constructor(...a) {
      super(...a);
      this.addEventListener("message", (e) => {
        const at = performance.now();
        if (typeof e.data !== "string") seen.events.push({ at, type: "audio" });
        else {
          const m = JSON.parse(e.data);
          seen.events.push({ at, type: m.type, kind: m.kind, text: m.text, code: m.code, last: m.last });
        }
      });
    }
  };
});
await page.goto(`${BASE}/profiles`);
const status = await page.evaluate(async () => (await fetch("/api/profiles", { method: "POST",
  headers: { "Content-Type": "application/json" }, body: JSON.stringify({ display_name: "Kavya", class: 8,
    school: "Test School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish", avatar: "leaf",
    username: "talkcheck", credential_type: "password", secret: "talk-check-secret", parent_pin: "9051",
    parent_consent: true }) })).status);
if (status !== 201) throw new Error(`sign-up failed ${status}`);
await page.goto(`${BASE}/app/learn`);
await page.waitForTimeout(1500);
await page.evaluate(() => (window.__t.events.length = 0));
const tap = await page.evaluate(() => performance.now());
await page.locator('section[aria-label="Voice"] button[aria-label="Talk"]').click();

const events = () => page.evaluate(() => window.__t.events);
const replies = (list) => {
  const out = [];
  for (const f of list.filter((e) => e.type === "caption" && e.kind === "final")) {
    const line = list.find((e) => e.at > f.at && e.type === "caption" && e.kind === "app");
    const audio = line && list.find((e) => e.at >= line.at && e.type === "audio");
    if (audio) out.push({ heard: f.text, said: line.text, ms: Math.round(audio.at - f.at) });
  }
  return out;
};
const end = Date.now() + 60000;
let list = [];
while (Date.now() < end) {
  await page.waitForTimeout(300);
  list = await events();
  if (replies(list).filter((r) => !r.said.includes("ம்ம்")).length >= TURNS) break;
}
await page.waitForTimeout(1500);
list = await events();
await browser.close();

const firstSound = list.find((e) => e.type === "audio");
const hello = firstSound ? Math.round(firstSound.at - tap) : null;
console.log(`hello: first sound ${hello} ms after the tap`);
const greeting = list.filter((e) => e.type === "caption" && e.kind === "app").map((e) => e.text);
console.log(`lines spoken: ${greeting.length}; first: ${greeting[0]} | next: ${greeting.find((t) => t !== greeting[0]) ?? "-"}`);
const done = replies(list);
for (const r of done) console.log(`turn: heard "${r.heard}" -> reply sound after ${r.ms} ms -> "${r.said}"`);
const errors = list.filter((e) => e.type === "error").map((e) => e.code);
console.log(`errors: ${errors.length ? errors : "none"}`);
const ok = hello !== null && hello <= 1500 && done.length >= 1 && done.every((r) => r.ms <= LIMIT_MS);
console.log(ok ? "the app greets and answers" : "FAILED");
process.exit(ok ? 0 : 1);
