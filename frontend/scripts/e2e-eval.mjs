// The hackathon evaluator's path, end to end, in brand-new browser contexts at 375, 1366 and 1920:
// splash, intro, 18+ gate, picker, demo family (Kavya, Arun), every page and its buttons, sign-up
// of a test student, log out, username sign-in on a second context, parent sign-in, admin, about.
// Fails on any console error, CSP violation, sideways scroll or "looks clickable but is not".
//   KT_URL=http://127.0.0.1:<port> SHOTS=dir node scripts/e2e-eval.mjs
// Server: KT_EVALUATION=1 KT_DEMO_FAMILIES=1 KT_VOICE_PROVIDER=sarvam against the fake Sarvam.
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const SHOTS = process.env.SHOTS || "eval-shots";
const WIDTHS = (process.env.WIDTHS || "375x812,1366x768,1920x1080").split(",").map((s) => s.split("x").map(Number));
mkdirSync(SHOTS, { recursive: true });
const failures = [];
const note = (ok, text) => { console.log((ok ? "ok   " : "FAIL ") + text); if (!ok) failures.push(text); };
const browser = await chromium.launch({ channel: "chrome", headless: true, args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] });

async function newPage(w, h, tag) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, permissions: ["microphone"] });
  const page = await ctx.newPage();
  page.__errors = [];
  page.on("console", (m) => { if (m.type() === "error") page.__errors.push(`${new URL(page.url()).pathname}: ${m.text().slice(0, 160)}`); });
  page.on("pageerror", (e) => page.__errors.push(`pageerror: ${e.message.slice(0, 160)}`));
  page.__tag = tag;
  return { ctx, page };
}

/** Overflow and "looks clickable but is not" on the current screen. */
async function audit(page, label, shot) {
  await page.waitForTimeout(700);
  const r = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const interactive = (el) => el.closest("a[href],button,input,select,textarea,label,summary,[role=button],[role=tab],[role=radio],[role=link],[role=checkbox],[tabindex]");
    const dead = [];
    for (const el of document.querySelectorAll("body *")) {
      const st = getComputedStyle(el);
      if (st.cursor !== "pointer") continue;
      if (interactive(el)) continue;
      const b = el.getBoundingClientRect();
      if (!b.width || !b.height) continue;
      dead.push(`${el.tagName.toLowerCase()} "${(el.textContent || "").trim().slice(0, 24)}"`);
      if (dead.length > 4) break;
    }
    return { overflow: document.documentElement.scrollWidth > vw + 1, dead };
  });
  note(!r.overflow, `${page.__tag} ${label}: no sideways scroll`);
  note(r.dead.length === 0, `${page.__tag} ${label}: nothing looks clickable that is not ${r.dead.join(" | ")}`);
  if (shot) await page.screenshot({ path: path.join(SHOTS, `${page.__tag}-${shot}.png`) });
}

async function step(page, label, fn) {
  try {
    await fn();
  } catch (e) {
    note(false, `${page.__tag} ${label}: ${String(e.message).split("\n")[0].slice(0, 160)}`);
    await page.screenshot({ path: path.join(SHOTS, `${page.__tag}-FAILED-${label.replace(/\W+/g, "-")}.png`) }).catch(() => undefined);
  }
}

const nav = async (page, to) => {
  await page.goto(`${BASE}${to}`);
  await page.waitForLoadState("networkidle").catch(() => undefined);
};

for (const [w, h] of WIDTHS) {
  const tag = String(w);
  const { ctx, page } = await newPage(w, h, tag);
  let parentPin = "";
  let newUser = `evalcheck${w}`;

  await step(page, "splash, intro, gate", async () => {
    await page.goto(`${BASE}/`);
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(SHOTS, `${tag}-01-first-screen.png`) });
    const gate = page.getByRole("heading", { name: "For adult evaluators" });
    if (await gate.waitFor({ timeout: 4000 }).then(() => true, () => false)) {
      await audit(page, "18+ gate", "02-gate");
      await page.getByRole("checkbox").check();
      await page.getByRole("button", { name: "Continue" }).click();
    }
    await page.waitForTimeout(2200);
    if (page.url().includes("/intro")) {
      await audit(page, "intro", "03-intro");
      await page.getByRole("button", { name: "Skip" }).click();
    }
    await page.waitForURL(/\/profiles/);
  });

  await step(page, "picker and demo family", async () => {
    await audit(page, "picker", "04-picker");
    await page.getByRole("button", { name: "Try the demo family" }).click();
    await page.getByText(/Demo parent PIN: \d{4}/).waitFor({ timeout: 15000 });
    parentPin = (await page.getByText(/Demo parent PIN: \d{4}/).textContent()).match(/\d{4}/)[0];
    await audit(page, "demo family", "05-demo-family");
  });

  for (const who of ["Arun", "Kavya"]) {
    await step(page, `sign in as ${who}`, async () => {
      await nav(page, "/profiles");
      await page.getByRole("button", { name: new RegExp(who) }).first().click();
      await page.waitForURL(/\/app\/home/);
      await page.getByRole("heading", { name: "Chapters" }).waitFor();
      await audit(page, `home (${who})`, `06-home-${who.toLowerCase()}`);
    });
  }

  await step(page, "talk: typed question, card, Simpler, Save", async () => {
    await nav(page, "/app/talk");
    await page.getByLabel("Type your doubt").fill("Light eppadi travel aagum?");
    await page.getByRole("button", { name: "Send" }).click();
    await page.locator("article").first().waitFor({ timeout: 30000 });
    await audit(page, "talk with a card", "07-talk-card");
    const simpler = page.getByRole("button", { name: "Simpler please" }).first();
    if (await simpler.count()) { await simpler.click(); await page.waitForTimeout(1500); }
    await page.getByRole("button", { name: "Save to notes" }).first().click();
    await page.getByText(/Saved to notes|coming soon/).first().waitFor({ timeout: 8000 });
  });

  await step(page, "lessons to a lesson with the four step buttons", async () => {
    await nav(page, "/app/lessons");
    await audit(page, "lessons", "08-lessons");
    await page.locator("button[aria-expanded]").first().click();
    await page.waitForTimeout(400);
    await page.locator("li ul button").first().click();
    await page.waitForURL(/\/app\/lesson\?/);
    await page.waitForTimeout(3000);
    const steps = page.getByRole("navigation", { name: "Lesson steps" }).getByRole("button");
    note((await steps.count()) === 4, `${tag} lesson: 4 step buttons`);
    await audit(page, "lesson", "09-lesson-story");
    for (const name of [/Story/, /You teach/, /Check/]) { await steps.filter({ hasText: name }).first().click(); await page.waitForTimeout(500); }
    await steps.filter({ hasText: /Idea map/ }).first().click();
    await page.getByRole("dialog", { name: "Idea map" }).waitFor();
    await page.screenshot({ path: path.join(SHOTS, `${tag}-10-idea-map.png`) });
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Stop lesson" }).click().catch(() => undefined);
  });

  await step(page, "exercises", async () => {
    await nav(page, "/app/exercises");
    await audit(page, "exercises", "11-exercises");
    const unit = page.getByRole("button", { name: /^Unit \d+$/ }).first();
    if (await unit.count()) {
      await unit.click();
      await page.getByRole("button", { name: /^\d+\. / }).first().click();
      await page.locator("button[aria-pressed]").filter({ hasText: /^\d+$/ }).first().click();
      await page.getByRole("button", { name: "Explain" }).click();
      await page.locator("article").first().waitFor({ timeout: 30000 });
      await audit(page, "exercise answer", "12-exercise-answer");
    }
  });

  await step(page, "revise / quiz", async () => {
    await nav(page, "/app/revise");
    await audit(page, "revise", "13-revise");
    const opt = page.getByRole("group", { name: "Options" }).getByRole("button").first();
    if (await opt.count()) {
      await opt.click();
      await page.getByRole("button", { name: /Next question|Finish/ }).waitFor({ timeout: 8000 });
      await audit(page, "quiz answered", "14-quiz-answered");
    }
  });

  await step(page, "to-dos add, tick, delete", async () => {
    await nav(page, "/app/todos");
    await page.getByLabel("New to-do").fill("Read page 42");
    await page.getByRole("button", { name: "Add" }).click();
    await page.getByText("Read page 42").first().waitFor({ timeout: 8000 });
    await page.getByRole("button", { name: "Mark done" }).first().click();
    await page.waitForTimeout(800);
    await audit(page, "to-dos", "15-todos");
    await page.getByRole("button", { name: "Delete" }).first().click();
    await page.waitForTimeout(800);
  });

  for (const [to, shot] of [["/app/coach", "16-coach"], ["/app/history", "17-sessions"], ["/app/notes", "18-notes"]]) {
    await step(page, shot, async () => { await nav(page, to); await audit(page, shot, shot); });
  }

  await step(page, "reports with parent PIN and print view", async () => {
    await nav(page, "/app/reports");
    await audit(page, "reports", "19-reports");
    await page.getByRole("button", { name: "Parent view" }).click();
    await page.getByLabel("Parent PIN").fill(parentPin);
    await page.getByRole("button", { name: "Open", exact: true }).click();
    await page.waitForTimeout(1500);
    await audit(page, "parent reports", "20-parent-reports");
    const [print] = await Promise.all([ctx.waitForEvent("page", { timeout: 8000 }), page.getByRole("link", { name: "Download PDF" }).click()]);
    await print.waitForLoadState();
    await print.screenshot({ path: path.join(SHOTS, `${tag}-21-print-view.png`) });
    note((await print.title()).length > 0 || (await print.content()).length > 200, `${tag} print view opens`);
    await print.close();
  });

  await step(page, "settings, every tab", async () => {
    await nav(page, "/app/settings");
    for (const t of ["Profile", "Voice", "Password", "Parent", "Look", "Privacy"]) {
      await page.getByRole("tab", { name: t }).click();
      await audit(page, `settings ${t}`, t === "Profile" ? "22-settings" : null);
    }
  });

  await step(page, "about and admin sign-in page", async () => {
    await nav(page, "/about");
    await audit(page, "about", "23-about");
    await nav(page, "/admin");
    await audit(page, "admin", "24-admin");
  });

  await step(page, "log out and sign up a test student", async () => {
    await nav(page, "/app/home");
    await page.getByRole("button", { name: "Open menu" }).click();
    await page.getByRole("button", { name: /log ?out/i }).click();
    await page.waitForURL(/\/profiles/);
    await page.getByRole("button", { name: /Add student/ }).click();
    await page.getByLabel("Your name").fill("Eval Student");
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: /^8/ }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByLabel("School name").fill("Test School");
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "English medium" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Tanglish" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Parrot" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("heading", { name: "Your username" }).waitFor();
    await page.getByLabel("Username").fill(newUser);
    await page.getByRole("button", { name: "Continue" }).click();
    await page.waitForTimeout(400);
    await page.getByLabel(/Password \(at least/).fill("eval-check-pass");
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("heading", { name: "Parent PIN" }).waitFor();
    await page.waitForTimeout(400);
    if (await page.getByLabel("Type it again").count()) {
      await page.getByLabel(/Parent PIN \(4/).fill(parentPin);
      await page.getByLabel("Type it again").fill(parentPin);
    } else await page.getByLabel("Parent PIN").fill(parentPin);
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: /Create .*profile/ }).click();
    await page.getByText("Let's check your voice").waitFor({ timeout: 10000 });
    await page.getByRole("button", { name: /Skip for now|Continue/ }).click();
    await page.getByRole("button", { name: "Start learning" }).click();
    await page.waitForURL(/\/app\/home/);
    note(true, `${tag} signed up ${newUser}`);
  });

  note(page.__errors.length === 0, `${tag} zero console errors on the main path ${[...new Set(page.__errors)].slice(0, 4).join(" | ")}`);

  // A second device: username sign-in, then parent sign-in.
  const second = await newPage(w, h, `${tag}-2nd`);
  await step(second.page, "second context: username and parent sign-in", async () => {
    const p2 = second.page;
    await p2.goto(`${BASE}/`);
    await p2.waitForTimeout(500);
    if (await p2.getByRole("heading", { name: "For adult evaluators" }).waitFor({ timeout: 4000 }).then(() => true, () => false)) {
      await p2.getByRole("checkbox").check();
      await p2.getByRole("button", { name: "Continue" }).click();
    }
    await nav(p2, "/signin");
    await audit(p2, "username sign-in", "25-signin");
    await p2.getByLabel("Your username").fill(newUser);
    await p2.getByLabel("Password or PIN").fill("eval-check-pass");
    await p2.getByRole("button", { name: "Sign in" }).last().click();
    await p2.waitForURL(/\/app\/home/, { timeout: 10000 });
    note(true, `${tag} username sign-in works on a second device`);
    await p2.getByRole("button", { name: "Open menu" }).click();
    await p2.getByRole("button", { name: /log ?out/i }).click();
    await p2.waitForURL(/\/profiles/);
    await nav(p2, "/signin?as=parent");
    await p2.getByRole("tab", { name: "Parent" }).click();
    await p2.getByLabel("One of your children's usernames").fill(newUser);
    await p2.getByLabel("Parent PIN (4 numbers)").fill(parentPin);
    await p2.getByRole("button", { name: "Sign in" }).last().click();
    await p2.waitForURL(/\/profiles/, { timeout: 10000 });
    await p2.waitForTimeout(800);
    note((await p2.getByRole("button", { name: /Eval Student/ }).count()) > 0, `${tag} parent sign-in shows the children on this device`);
    await audit(p2, "picker after parent sign-in", "26-parent-picker");
  });
  note(second.page.__errors.length === 0, `${tag}-2nd zero console errors ${[...new Set(second.page.__errors)].slice(0, 3).join(" | ")}`);
  await second.ctx.close();
  await ctx.close();
}
await browser.close();
console.log(failures.length ? `FAIL: ${failures.length}` : "PASS: the evaluator path");
if (failures.length) process.exit(1);
