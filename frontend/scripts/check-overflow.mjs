// Walks every route at 375, 768 and 1280 px in the installed Chrome (playwright-core, no browser
// download), fails if anything scrolls or sticks out sideways, and saves screenshots.
//
//   KT_URL=http://127.0.0.1:5180 SHOTS=../shots node scripts/check-overflow.mjs
//
// Works against the dev stub (`npm run dev:stub`) or the real backend. It signs up one test
// student through the real UI on the first width (or logs in if it already exists).
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:5180";
const SHOTS = process.env.SHOTS || "";
const BLOCK_FONTS = process.env.BLOCK_FONTS === "1";
const NAME = process.env.KT_NAME || "Overflow Check";
const SECRET = process.env.KT_SECRET || "check-pass-1";
const PARENT_PIN = process.env.KT_PARENT_PIN || "2468";
const WIDTHS = [
  [375, 812, "phone"],
  [768, 1024, "tablet"],
  [1280, 800, "laptop"],
];
const APP_ROUTES = ["learn", "doubt", "revise", "progress", "reports", "settings", "help"];
const ORB_STATES = ["idle", "listening", "hearing", "thinking", "speaking", "teaching"]; // ?orb= previews work on the dev server only

if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const failures = [];
const checked = [];

async function overflow(page) {
  return page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const out = [];
    if (document.documentElement.scrollWidth > vw + 1) out.push(`document scrollWidth ${document.documentElement.scrollWidth} > ${vw}`);
    if (document.body.scrollWidth > vw + 1) out.push(`body scrollWidth ${document.body.scrollWidth} > ${vw}`);
    // Elements sticking out past the right edge, unless an ancestor clips or scrolls them.
    const clipped = (el) => {
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const ox = getComputedStyle(p).overflowX;
        if (ox === "auto" || ox === "scroll" || ox === "hidden" || ox === "clip") return true;
      }
      return false;
    };
    for (const el of document.querySelectorAll("body *")) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      if (r.right > vw + 1 || r.left < -1) {
        const st = getComputedStyle(el);
        if (st.position === "fixed" && (r.right <= 0 || r.left >= vw)) continue; // off-canvas drawer
        if (clipped(el)) continue;
        out.push(`${el.tagName.toLowerCase()}.${String(el.className).slice(0, 60)} [${Math.round(r.left)}..${Math.round(r.right)}]`);
        if (out.length > 6) break;
      }
    }
    return out;
  });
}

async function check(page, label, shotName) {
  await page.waitForTimeout(450);
  const o = await overflow(page);
  checked.push(label);
  if (o.length) failures.push(`${label}: ${o.join("; ")}`);
  if (SHOTS && shotName) await page.screenshot({ path: path.join(SHOTS, `${shotName}.png`) });
}

const click = (page, name) => page.getByRole("button", { name, exact: false }).first().click();

async function signup(page, tag) {
  await page.goto(`${BASE}/signup`);
  await check(page, `${tag} /signup name`, `${tag}-signup-1-name`);
  await page.getByLabel("Your name").fill(NAME);
  await click(page, "Continue");
  await page.getByRole("button", { name: /^9/ }).click();
  await check(page, `${tag} /signup class`, `${tag}-signup-2-class`);
  await click(page, "Continue");
  await page.getByLabel("School name").fill("Government Higher Secondary School");
  await click(page, "Continue");
  await check(page, `${tag} /signup board`, `${tag}-signup-4-board`);
  await click(page, "Continue");
  await click(page, "Tamil medium");
  await click(page, "Continue");
  await click(page, "Tanglish");
  await click(page, "Continue");
  await page.getByRole("button", { name: "Parrot" }).click();
  await check(page, `${tag} /signup avatar`, `${tag}-signup-7-avatar`);
  await click(page, "Continue");
  await page.waitForTimeout(600); // suggestions
  await check(page, `${tag} /signup username`, `${tag}-signup-8-username`);
  await click(page, "Continue");
  await page.getByLabel(/Password \(at least/).fill(SECRET);
  await click(page, "Continue");
  await page.getByRole("heading", { name: "Parent PIN" }).waitFor();
  await page.waitForTimeout(400); // let the step transition finish
  const confirm = page.getByLabel("Type it again");
  if (await confirm.count()) {
    await page.getByLabel(/Parent PIN \(4/).fill(PARENT_PIN);
    await confirm.fill(PARENT_PIN);
  } else await page.getByLabel("Parent PIN").fill(PARENT_PIN);
  await check(page, `${tag} /signup parentPin`, `${tag}-signup-10-parentpin`);
  await click(page, "Continue");
  await page.getByRole("checkbox").check();
  await check(page, `${tag} /signup consent`, `${tag}-signup-11-consent`);
  await click(page, "Create profile");
  await page.getByText("Let's check your voice").waitFor({ timeout: 8000 });
  await check(page, `${tag} /signup voiceCheck`, `${tag}-signup-12-voice`);
  await click(page, "Skip for now");
  await check(page, `${tag} /signup welcome`, `${tag}-signup-13-welcome`);
  await click(page, "Start learning");
  await page.waitForURL(/\/app\/learn/);
}

async function login(page) {
  await page.goto(`${BASE}/profiles`);
  await page.getByRole("button", { name: new RegExp(NAME) }).click();
  await page.locator('input[type="password"]').fill(SECRET);
  await page.getByRole("button", { name: "Log in" }).click();
  await page.waitForURL(/\/app\/learn/);
}

const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const [w, h, tag] of WIDTHS) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    if (BLOCK_FONTS) await ctx.route(/fonts\.(googleapis|gstatic)\.com/, (r) => r.abort());
    const page = await ctx.newPage();
    page.on("pageerror", (e) => failures.push(`${tag} page error: ${e.message}`));

    await page.goto(`${BASE}/`);
    await check(page, `${tag} / splash`, `${tag}-01-splash`);
    await page.waitForURL(/\/intro/, { timeout: 5000 });
    await check(page, `${tag} /intro`, `${tag}-02-intro`);
    await page.getByRole("tab", { name: "Slide 4" }).click();
    await page.waitForTimeout(700);
    await check(page, `${tag} /intro last`, `${tag}-02-intro-last`);
    await page.goto(`${BASE}/profiles`);
    await check(page, `${tag} /profiles`, `${tag}-03-profiles`);

    const exists = await page.getByRole("button", { name: new RegExp(NAME) }).count();
    if (exists) {
      // Still check (and shoot) the first sign-up steps at this width, without submitting.
      await page.goto(`${BASE}/signup`);
      await check(page, `${tag} /signup name`, `${tag}-signup-1-name`);
      await page.getByLabel("Your name").fill("Kavya");
      await click(page, "Continue");
      await page.getByRole("button", { name: /^9/ }).click();
      await check(page, `${tag} /signup class`, `${tag}-signup-2-class`);
      await click(page, "Continue");
      await page.getByLabel("School name").fill("Government Higher Secondary School, Tirunelveli");
      await click(page, "Continue");
      await click(page, "Continue");
      await click(page, "Tamil medium");
      await click(page, "Continue");
      await click(page, "Tanglish");
      await click(page, "Continue");
      await check(page, `${tag} /signup avatar`, `${tag}-signup-7-avatar`);
      await login(page);
    }
    else await signup(page, tag);

    for (const s of ORB_STATES) {
      await page.goto(`${BASE}/app/learn?orb=${s}`);
      await page.getByText("Vanakkam").first().waitFor();
      await check(page, `${tag} /app/learn orb=${s}`, `${tag}-05-home-${s}`);
    }
    if (w < 1200) {
      await page.goto(`${BASE}/app/learn`);
      await page.getByRole("button", { name: "Open menu" }).click();
      await check(page, `${tag} drawer`, `${tag}-06-drawer`);
      await page.keyboard.press("Escape");
    }
    for (const r of APP_ROUTES) {
      await page.goto(`${BASE}/app/${r}`);
      await check(page, `${tag} /app/${r}`, `${tag}-app-${r}`);
    }
    await page.goto(`${BASE}/app/settings`);
    for (const t of ["Voice", "Password", "Parent"]) {
      await page.getByRole("tab", { name: t }).click();
      await check(page, `${tag} settings ${t}`, `${tag}-08-settings-${t.toLowerCase()}`);
    }
    await page.goto(`${BASE}/admin`);
    await check(page, `${tag} /admin`, `${tag}-09-admin`);
    if (process.env.KT_ADMIN_USER && process.env.KT_ADMIN_PASS && (await page.getByLabel("Admin username").count())) {
      await page.getByLabel("Admin username").fill(process.env.KT_ADMIN_USER);
      await page.getByLabel("Admin password").fill(process.env.KT_ADMIN_PASS);
      await page.getByRole("button", { name: "Sign in" }).click();
      await page.getByText("Sarvam spend").waitFor();
      await check(page, `${tag} /admin signed in`, `${tag}-09-admin-library`);
      await page.getByRole("button", { name: "Log out" }).click();
    }
    await page.goto(`${BASE}/login/does-not-exist`);
    await check(page, `${tag} /login`, `${tag}-04-login`);
    await ctx.close();
  }
} finally {
  await browser.close();
}

console.log(`checked ${checked.length} screens at ${WIDTHS.map((x) => x[0]).join(", ")} px${BLOCK_FONTS ? " (Google Fonts blocked)" : ""}`);
if (failures.length) {
  console.error(`FAIL: ${failures.length} problem(s)`);
  for (const f of failures) console.error(" - " + f);
  process.exit(1);
}
console.log("PASS: no horizontal overflow on any screen");
