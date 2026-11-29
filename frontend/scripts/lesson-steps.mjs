// The four lesson step buttons are real buttons: Story sends lesson.repeat, You teach and Check
// send lesson.goto, Idea map opens the sheet. Keyboard reachable and at least 44 px tall.
//   KT_URL=http://127.0.0.1:<port> node scripts/lesson-steps.mjs   (fake Sarvam, FRESH data dir)
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const browser = await chromium.launch({ channel: "chrome", headless: true, args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] });
const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 }, permissions: ["microphone"] })).newPage();
const sent = [];
const got = [];
page.on("websocket", (ws) => {
  ws.on("framesent", (f) => { try { sent.push(JSON.parse(f.payload).type); } catch { /* audio */ } });
  ws.on("framereceived", (f) => { try { got.push(JSON.parse(f.payload)); } catch { /* audio */ } });
});
const failures = [];
const note = (ok, text) => { console.log((ok ? "ok   " : "FAIL ") + text); if (!ok) failures.push(text); };

await page.goto(`${BASE}/profiles`);
const st = await page.evaluate(async () => (await fetch("/api/profiles", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ display_name: "Step Check", class: 8, school: "Test School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish", avatar: "leaf", username: "stepcheck", credential_type: "password", secret: "step-check-8", parent_pin: "2580", parent_consent: true }) })).status);
if (st !== 201) throw new Error("sign-up " + st);
await page.goto(`${BASE}/app/lessons`);
await page.getByLabel("Find a topic").fill("NASA");
await page.locator("button", { hasText: "NASA" }).first().click();
await page.waitForURL(/\/app\/lesson/);
const t0 = Date.now();
while (!got.some((m) => m.type === "lesson.story") && Date.now() - t0 < 20000) await page.waitForTimeout(200);
note(got.some((m) => m.type === "lesson.story"), "the lesson started (a story line arrived)");

const nav = page.getByRole("navigation", { name: "Lesson steps" });
const buttons = nav.getByRole("button");
note((await buttons.count()) === 4, `4 step buttons (${await buttons.count()})`);
for (let i = 0; i < 4; i++) {
  const box = await buttons.nth(i).boundingBox();
  note(!!box && box.height >= 44, `step ${i + 1} is ${Math.round(box?.height ?? 0)} px tall`);
}
const sentAfter = async (fn, type) => {
  const n = sent.length;
  await fn();
  await page.waitForTimeout(600);
  return sent.slice(n).includes(type);
};
note(await sentAfter(() => nav.getByRole("button", { name: /Story/ }).click(), "lesson.repeat"), "Story sends lesson.repeat");
note(await sentAfter(() => nav.getByRole("button", { name: /You teach/ }).click(), "lesson.goto"), "You teach sends lesson.goto");
note(await sentAfter(() => nav.getByRole("button", { name: /Check/ }).click(), "lesson.goto"), "Check sends lesson.goto");
await nav.getByRole("button", { name: /Idea map/ }).click();
note(await page.getByRole("dialog", { name: "Idea map" }).isVisible(), "Idea map opens the idea-map sheet");
await page.keyboard.press("Escape");
// keyboard: focus the first step and activate it with Enter
await nav.getByRole("button", { name: /Story/ }).focus();
note(await sentAfter(() => page.keyboard.press("Enter"), "lesson.repeat"), "Story works from the keyboard (Enter)");
await browser.close();
console.log(failures.length ? `FAIL: ${failures.length}` : "PASS: all four step buttons work");
if (failures.length) process.exit(1);
