// Exercises page check: practice with a friend, fully by hand (no voice at all).
// Picks unit 1, part 1 of the class 8 book and, at 375, 1366 and 1920 wide:
//   - an option card is the top element at its own centre (nothing covers it, not the dock),
//     a tap only highlights it and the choice can be changed; nothing submits by itself;
//   - Check answer on a wrong option: a kind line (never a bare red X), Hint shows the hint,
//     Try again opens the cards, a second wrong try brings the explanation and a teach-back
//     prompt; Next goes on, the right option gets "Semma!" and the reason;
//   - Quiet mode is remembered after a reload; "Ask Thunai about this" sends the exercise's ids;
//   - no sideways scroll and no console errors; screenshots at 375 and 1366.
// Server: the fake Sarvam (tests/fake_sarvam.py) with KT_FAKE_EXERCISE=1 so the check gets a
// canned, real-looking verdict (option c is right), KT_VOICE_PROVIDER=sarvam, KT_NO_WARMUP=1,
// and a DATA_DIR holding data/exercises (a temp copy: never the real data folder), on a free port.
//   KT_URL=http://127.0.0.1:<port> SHOTS=dir node scripts/exercises-check.mjs   (FRESH data dir, or one this script already used)
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const SHOTS = process.env.SHOTS || "exercises-check";
mkdirSync(SHOTS, { recursive: true });
const failures = [];
const note = (ok, text) => { console.log((ok ? "ok   " : "FAIL ") + text); if (!ok) failures.push(text); };
const browser = await chromium.launch({ channel: "chrome", headless: true });

for (const [w, h] of [[375, 812], [1366, 768], [1920, 1080]]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  const checks = [];
  const doubts = [];
  page.on("request", (r) => {
    if (r.url().endsWith("/api/exercises/check")) checks.push(r.postDataJSON());
    if (r.url().endsWith("/api/explain")) doubts.push(r.postDataJSON());
  });
  await page.goto(`${BASE}/profiles`);
  // sign in the test student (made on the first run against this data dir)
  await page.evaluate(async () => {
    const H = { "Content-Type": "application/json" };
    if ((await fetch("/api/login", { method: "POST", headers: H, body: JSON.stringify({ username: "arulexercise", secret: "arul-exercise-8" }) })).ok) return;
    await fetch("/api/profiles", { method: "POST", headers: H, body: JSON.stringify({ display_name: "Arul", class: 8, school: "Test School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish", avatar: "leaf", username: "arulexercise", credential_type: "password", secret: "arul-exercise-8", parent_pin: "2580", parent_consent: true }) });
  });
  errors.length = 0; // a first-run "no such user" on sign-in is not a page error
  await page.goto(`${BASE}/app/exercises`);
  await page.getByRole("heading", { name: "Exercises" }).waitFor();

  // Quiet mode: on, and still on after a reload (per student)
  const quiet = page.getByRole("switch", { name: "Quiet mode" });
  if ((await quiet.getAttribute("aria-checked")) !== "true") await quiet.click();
  await page.reload();
  await page.getByRole("heading", { name: "Exercises" }).waitFor();
  note((await page.getByRole("switch", { name: "Quiet mode" }).getAttribute("aria-checked")) === "true", `${w}px: quiet mode is remembered`);

  await page.getByRole("button", { name: "Unit 1", exact: true }).click();
  await page.getByRole("button", { name: /^1\. Choose/ }).click();
  await page.getByTestId("q-of").waitFor();
  note((await page.getByTestId("q-of").textContent()).startsWith("Question 1 of"), `${w}px: header says question 1 of N`);

  const card = (letter) => page.locator(`[data-option="${letter}"]`);
  // nothing covers the cards, even scrolled to the bottom with the dock there
  for (const scroll of [false, true]) {
    if (scroll) await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await card("a").scrollIntoViewIfNeeded();
    const top = await card("a").evaluate((el) => {
      const b = el.getBoundingClientRect();
      const hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
      return !!hit && (hit === el || el.contains(hit));
    });
    note(top, `${w}px: option a is on top at its centre${scroll ? " (after scrolling down)" : ""}`);
  }

  // a tap only highlights, and the choice can change
  await card("b").click();
  await card("a").click();
  note((await card("a").getAttribute("aria-checked")) === "true" && (await card("b").getAttribute("aria-checked")) === "false", `${w}px: a tap highlights; the choice can change`);
  await page.waitForTimeout(400);
  note(checks.length === 0, `${w}px: nothing is sent until Check answer`);

  // wrong -> kind line -> Hint -> Try again -> wrong again -> explanation + teach-back
  await page.getByRole("button", { name: "Check answer" }).click();
  await page.locator('[data-feedback="kind"]').waitFor();
  note(checks[0]?.answer === "a" && checks[0]?.try_no === 1, `${w}px: the check sent option a, try 1`);
  note(!(await page.locator('[data-feedback="kind"]').textContent()).match(/wrong|✗|❌/i), `${w}px: wrong is a kind line, not a red X`);
  await page.getByRole("button", { name: "Hint", exact: true }).click();
  await page.getByTestId("hint").waitFor();
  note(true, `${w}px: Hint shows the hint`);
  if (w === 375) await page.screenshot({ path: path.join(SHOTS, `exercises-hint-${w}.png`), fullPage: true });
  await page.getByRole("button", { name: "Try again" }).click();
  await card("b").click();
  await page.getByRole("button", { name: "Check answer" }).click();
  await page.locator('[data-feedback="explanation"]').waitFor();
  note(checks[1]?.answer === "b" && checks[1]?.try_no === 2, `${w}px: try 2 sent option b`);
  note(await page.locator('[data-feedback="teach-back"]').isVisible(), `${w}px: explanation, then a teach-back prompt`);
  await page.screenshot({ path: path.join(SHOTS, `exercises-explained-${w}.png`), fullPage: true });

  // Next -> right
  await page.getByRole("button", { name: "Next" }).click();
  await page.waitForFunction(() => document.querySelector('[data-testid="q-of"]')?.textContent?.startsWith("Question 2"));
  await card("c").click();
  await page.getByRole("button", { name: "Check answer" }).click();
  await page.locator('[data-feedback="right"]').waitFor();
  note(/Semma|Super/.test(await page.locator('[data-feedback="right"]').textContent()), `${w}px: right celebrates with the reason`);
  await page.screenshot({ path: path.join(SHOTS, `exercises-right-${w}.png`), fullPage: true });
  note((await page.getByTestId("ideas-today").count()) === 1, `${w}px: ideas practised today are listed`);

  // a doubt about this question carries its ids (the card is built from its own row)
  await page.getByRole("button", { name: "Ask Thunai about this" }).click();
  await page.getByPlaceholder(/What is not clear/).fill("why is it c?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await page.waitForTimeout(1500);
  const d = doubts.at(-1);
  note(!!d && d.exercise?.unit_no === 1 && d.exercise?.part_no === 1 && d.exercise?.q_no === 2, `${w}px: the doubt names the exercise (unit 1, part 1, q 2)`);

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  note(!overflow, `${w}px: no sideways scroll`);
  const real = errors.filter((e) => !/ws:|WebSocket|getUserMedia/i.test(e));
  note(real.length === 0, `${w}px: no console errors ${real.slice(0, 2).join(" | ")}`);
  await ctx.close();
}
await browser.close();
console.log(failures.length ? `FAIL: ${failures.length}` : "PASS: Exercises");
if (failures.length) process.exit(1);
