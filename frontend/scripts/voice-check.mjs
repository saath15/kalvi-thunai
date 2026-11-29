// Real browser, fake microphone, a fake speech provider behind the server. Checks that the mic can
// start under the Content-Security-Policy, and that sound, mic and socket all stop within half a
// second when the student leaves (another screen, log out, hidden tab).
//   KT_URL=http://127.0.0.1:PORT node scripts/voice-check.mjs        (server with a speech key)
// Needs a FRESH data dir. Test values only.
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:8791";
const failures = [];
const note = (ok, text) => {
  console.log((ok ? "ok   " : "FAIL ") + text);
  if (!ok) failures.push(text);
};

const browser = await chromium.launch({
  channel: "chrome",
  headless: true,
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"],
});
const ctx = await browser.newContext({ viewport: { width: 1366, height: 800 }, permissions: ["microphone"] });
const page = await ctx.newPage();
const consoleProblems = [];
page.on("console", (m) => {
  if (/Content Security Policy|worklet|blob:/i.test(m.text())) consoleProblems.push(m.text().slice(0, 220));
});

// Record every audio source, microphone track and socket the page creates.
await page.addInitScript(() => {
  const seen = (window.__voice = { sources: [], tracks: [], sockets: [], replaced: 0 });
  const make = AudioContext.prototype.createBufferSource;
  AudioContext.prototype.createBufferSource = function () {
    const node = make.call(this);
    const rec = { started: false, over: false, ctx: this };
    const start = node.start.bind(node);
    const stop = node.stop.bind(node);
    node.start = (...a) => ((rec.started = true), (rec.t = performance.now()), start(...a));
    node.stop = (...a) => ((rec.over = true), stop(...a));
    node.addEventListener("ended", () => (rec.over = true));
    seen.sources.push(rec);
    return node;
  };
  const media = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async (c) => {
    const stream = await media(c);
    seen.tracks.push(...stream.getTracks());
    return stream;
  };
  const Real = window.WebSocket;
  window.WebSocket = class extends Real {
    constructor(...a) {
      super(...a);
      if (String(a[0]).endsWith("/ws")) {
        seen.sockets.push(this);
        this.addEventListener("message", (e) => {
          if (typeof e.data === "string" && e.data.includes('"replaced"')) seen.replaced += 1;
        });
      }
    }
  };
});
const state = () =>
  page.evaluate(() => ({
    playing: window.__voice.sources.filter((s) => s.started && !s.over && s.ctx.state !== "closed").length,
    liveTracks: window.__voice.tracks.filter((t) => t.readyState !== "ended").length,
    openSockets: window.__voice.sockets.filter((s) => s.readyState === 0 || s.readyState === 1).length,
    tracks: window.__voice.tracks.length,
    sources: window.__voice.sources.length,
  }));

await page.goto(`${BASE}/profiles`);
const status = await page.evaluate(async () => {
  const r = await fetch("/api/profiles", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      display_name: "Voice Check", class: 8, school: "Test School", board: "TN_STATE_BOARD", medium: "english",
      talk_language: "tanglish", avatar: "leaf", username: "voicecheck", credential_type: "password",
      secret: "voice-check-secret", parent_pin: "9051", parent_consent: true,
    }),
  });
  return r.status;
});
if (status !== 201) throw new Error(`sign-up failed with ${status}`);

// 1) The capture worklet and the voice-detection worklet load under the real policy.
await page.goto(`${BASE}/app/learn`);
await page.waitForTimeout(1500);
const loaded = await page.evaluate(async () => {
  const c = new AudioContext();
  try {
    await c.audioWorklet.addModule("/pcm-capture-worklet.js");
    new AudioWorkletNode(c, "kalvi-pcm-capture");
    return "ok";
  } catch (e) {
    return String(e);
  } finally {
    await c.close();
  }
});
note(loaded === "ok", `the mic worklet loads under the policy (${loaded})`);

/** Poll from outside the page: Playwright's waitForFunction needs eval, which the policy blocks. */
async function until(check, what, timeout = 8000) {
  const end = Date.now() + timeout;
  while (!(await page.evaluate(check))) {
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await page.waitForTimeout(100);
  }
}

async function startTalking() {
  const before = await page.evaluate(() => ((window.__tap = performance.now()), window.__voice.sources.length));
  await page.getByRole("button", { name: "Talk", exact: true }).first().click();
  const connecting = await page.getByText("Connecting…").first().isVisible().catch(() => false);
  await until(() => window.__voice.sources.length > 0 && window.__voice.sources.some((s) => s.started && s.t >= window.__tap), "the first sound after the tap").catch(() => undefined);
  const ms = await page.evaluate((n) => { const s = window.__voice.sources.slice(n).find((x) => x.started); return s ? Math.round(s.t - window.__tap) : null; }, before);
  console.log(`     tap to first sound: ${ms ?? "none"} ms; showed Connecting…: ${connecting}`);
  await until(() => window.__voice.tracks.some((t) => t.readyState === "live"), "the mic");
  await page.waitForTimeout(1200); // voice detection loads
  // a long spoken line from the (fake) provider, sent over the app's own socket
  await page.evaluate(() => {
    const ws = window.__voice.sockets.filter((s) => s.readyState === 1).at(-1);
    ws.send(JSON.stringify({ type: "say", phrase: "flip" }));
  });
  await until(() => window.__voice.sources.some((s) => s.started && !s.over), "the app's voice");
  const s = await state();
  note(s.liveTracks > 0 && s.openSockets > 0 && s.playing > 0,
    `talking: ${s.playing} sound(s) playing, ${s.liveTracks} mic track(s), ${s.openSockets} socket(s)`);
}

async function leftWithin(label, act) {
  await act();
  await page.waitForTimeout(500);
  const s = await state();
  note(s.playing === 0 && s.liveTracks === 0 && s.openSockets === 0,
    `${label}: after 500 ms ${s.playing} playing, ${s.liveTracks} mic track(s) live, ${s.openSockets} socket(s) open`);
}

// 2) One socket for the whole tab: talk for 20 s while moving Home -> Talk -> Lessons.
await startTalking();
{
  let most = 0;
  for (const [name, path] of [["Home", "/app/home"], ["Talk", "/app/talk"], ["Lessons", "/app/lessons"], ["Home", "/app/home"]]) {
    await page.getByRole("link", { name, exact: true }).first().click();
    await page.waitForURL(new RegExp(path));
    for (let i = 0; i < 10; i++) {
      await page.waitForTimeout(500);
      most = Math.max(most, (await state()).openSockets);
    }
  }
  const replaced = await page.evaluate(() => window.__voice.replaced);
  const s = await state();
  note(most === 1 && replaced === 0 && s.liveTracks > 0,
    `20 s of talk across Home, Talk and Lessons: at most ${most} socket(s) open, ${replaced} replaced, mic ${s.liveTracks ? "still live" : "stopped"}`);
  // The mic button interrupts a reply first, then stops; tap until Talk is back.
  for (let i = 0; i < 12 && !(await page.getByRole("button", { name: "Talk", exact: true }).count()); i++) {
    await page.getByRole("button", { name: "Stop", exact: true }).first().click();
    await page.waitForTimeout(700);
  }
}

await startTalking();
await leftWithin("hidden tab", () =>
  page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
    document.dispatchEvent(new Event("visibilitychange"));
  }));
await page.evaluate(() => Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" }));

await startTalking();
await leftWithin("page closing", () => page.evaluate(() => window.dispatchEvent(new Event("pagehide"))));

await startTalking();
await leftWithin("log out", async () => {
  // Log out lives in the menu (drawer) on every screen size.
  if (!(await page.getByRole("button", { name: /log ?out/i }).first().isVisible())) await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("button", { name: /log ?out/i }).first().click();
});

note(consoleProblems.length === 0, `no policy, worklet or blob errors in the console (${consoleProblems.length})`);
for (const p of [...new Set(consoleProblems)]) console.log("     " + p);
await browser.close();
if (failures.length) process.exit(1);
console.log("the voice stops when the student leaves");
