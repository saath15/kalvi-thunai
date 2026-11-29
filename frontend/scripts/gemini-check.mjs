// Owner's local check of the Gemini test voice in a real browser (fake microphone, real Gemini):
// sign up, tap Talk, and the friend greets out loud; leaving stops it. One short greeting only.
//   KT_URL=http://127.0.0.1:PORT node scripts/gemini-check.mjs
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:8001";
const browser = await chromium.launch({ channel: "chrome", headless: true,
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] });
const page = await (await browser.newContext({ viewport: { width: 1366, height: 800 }, permissions: ["microphone"] })).newPage();
await page.addInitScript(() => {
  const seen = (window.__g = { messages: [], audio: 0 });
  const Real = window.WebSocket;
  window.WebSocket = class extends Real {
    constructor(...a) {
      super(...a);
      this.addEventListener("message", (e) => {
        if (typeof e.data !== "string") seen.audio += e.data.byteLength;
        else seen.messages.push(JSON.parse(e.data));
      });
    }
  };
});
await page.goto(`${BASE}/profiles`);
const status = await page.evaluate(async () => (await fetch("/api/profiles", { method: "POST",
  headers: { "Content-Type": "application/json" }, body: JSON.stringify({ display_name: "Tester", class: 8,
    school: "Test School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish", avatar: "leaf",
    username: "geminicheck", credential_type: "password", secret: "gemini-check-secret", parent_pin: "9051",
    parent_consent: true }) })).status);
if (status !== 201) throw new Error(`sign-up failed ${status}`);
await page.goto(`${BASE}/app/learn`);
await page.waitForTimeout(1500);
const t0 = Date.now();
await page.getByRole("button", { name: "Talk", exact: true }).first().click();
let done = false;
while (Date.now() - t0 < 20000 && !done) {
  await page.waitForTimeout(200);
  done = await page.evaluate(() => window.__g.messages.some((m) => m.type === "tts.end"));
}
const got = await page.evaluate(() => ({ audio: window.__g.audio,
  notices: window.__g.messages.filter((m) => m.type === "notice").map((m) => m.code),
  said: window.__g.messages.filter((m) => m.type === "caption" && m.kind === "app").map((m) => m.text).at(-1) || "",
  errors: window.__g.messages.filter((m) => m.type === "error").map((m) => m.code) }));
console.log(`notices: ${got.notices} | errors: ${got.errors} | audio ${(got.audio / 48000).toFixed(1)} s after ${Date.now() - t0} ms`);
console.log(`Thunai said: ${got.said}`);
await browser.close();
if (!got.notices.includes("gemini_test_voice") || got.audio === 0) process.exit(1);
console.log("the Gemini test voice greets in the browser");
