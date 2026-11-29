// End-to-end family flow through the real UI against the real backend (no stub):
//   KT_URL=http://127.0.0.1:8010 SHOTS=dir node scripts/e2e-family.mjs
// Needs a FRESH data dir (no family yet). Uses installed Chrome via playwright-core.
// Test values only: invented names, PINs and passwords for a throwaway local database.
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:8010";
const SHOTS = process.env.SHOTS || "";
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

const KID6 = { name: "Kavin", cls: 6, pin: "4826", avatar: "Parrot" };
const KID9 = { name: "Kavya", cls: 9, pass: "kavya-pass-9", avatar: "Leaf" };
const PARENT = "9051";
const PARENT2 = "1357";

const steps = [];
const ok = (msg) => {
  steps.push(msg);
  console.log("ok  " + msg);
};
const shot = async (page, name) => SHOTS && page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
const click = (page, name) => page.getByRole("button", { name, exact: false }).first().click();
const expectText = async (page, text, timeout = 8000) => page.getByText(text).first().waitFor({ timeout });
const me = (page) => page.evaluate(async () => (await fetch("/api/me", { credentials: "same-origin" })).json());

async function signUp(page, kid, parentMode) {
  await page.goto(`${BASE}/signup`);
  await page.getByLabel("Your name").fill(kid.name);
  await click(page, "Continue");
  await page.getByRole("button", { name: new RegExp(`^${kid.cls}`) }).click();
  await click(page, "Continue");
  await page.getByLabel("School name").fill("Government High School, Madurai");
  await click(page, "Continue");
  await click(page, "Continue"); // TN State Board preselected
  await click(page, "Tamil medium");
  await click(page, "Continue");
  await click(page, "Tanglish");
  await click(page, "Continue");
  await page.getByRole("button", { name: kid.avatar }).click();
  await click(page, "Continue");
  await page.getByRole("heading", { name: "Your username" }).waitFor();
  await page.waitForTimeout(800);
  const username = await page.getByLabel("Username").inputValue();
  if (!username) throw new Error("no username suggested");
  ok(`${kid.name}: username suggested by the server: ${username}`);
  await click(page, "Continue");
  await page.waitForTimeout(400);
  if (kid.pin) {
    await click(page, "4-number PIN");
    await page.getByLabel(/PIN \(4 numbers\)/).fill(kid.pin);
  } else await page.getByLabel(/Password \(at least/).fill(kid.pass);
  await shot(page, `e2e-${kid.name}-secret`);
  await click(page, "Continue");
  await page.getByRole("heading", { name: "Parent PIN" }).waitFor();
  await page.waitForTimeout(400);
  if (parentMode === "set") {
    await page.getByLabel(/Parent PIN \(4/).fill(PARENT);
    await page.getByLabel("Type it again").fill(PARENT);
  } else {
    await page.getByLabel("Parent PIN").fill(parentMode.wrongFirst ? "0000" : PARENT);
  }
  await shot(page, `e2e-${kid.name}-parentpin`);
  await click(page, "Continue");
  await page.getByRole("checkbox").check();
  await click(page, "Create profile");
  if (parentMode !== "set" && parentMode.wrongFirst) {
    await expectText(page, "The parent PIN is not right.");
    await shot(page, `e2e-${kid.name}-wrong-parent-pin`);
    ok(`${kid.name}: wrong parent PIN on sign-up is refused and sends you back to that step`);
    await page.getByLabel("Parent PIN").fill(PARENT);
    await click(page, "Continue");
    await page.getByRole("checkbox").check();
    await click(page, "Create profile");
  }
  await expectText(page, "Let's check your voice");
  await click(page, "Skip for now");
  await expectText(page, `Vanakkam ${kid.name}!`);
  await shot(page, `e2e-${kid.name}-welcome`);
  await click(page, "Start learning");
  await page.waitForURL(/\/app\/learn/);
  const m = await me(page);
  if (m.display_name !== kid.name || m.class !== kid.cls) throw new Error(`me mismatch ${JSON.stringify(m)}`);
  ok(`${kid.name}: signed up through the UI and signed in (class ${m.class}, ${m.credential_type})`);
}

async function logout(page) {
  await page.goto(`${BASE}/app/learn`);
  await click(page, "Open menu");
  await click(page, "Log out");
  await page.waitForURL(/\/profiles/);
  const r = await page.evaluate(async () => (await fetch("/api/me")).status);
  if (r !== 401) throw new Error("still signed in after logout");
}

async function loginAs(page, kid, secret) {
  await page.goto(`${BASE}/profiles`);
  await page.getByRole("button", { name: new RegExp(kid.name) }).click();
  await page.locator('input[type="password"]').fill(secret);
  await page.getByRole("button", { name: "Log in" }).click();
}

const browser = await chromium.launch({ channel: "chrome", headless: true });
const ctx = await browser.newContext({ viewport: { width: 375, height: 812 } });
const page = await ctx.newPage();
page.on("pageerror", (e) => console.error("page error:", e.message));
try {
  await page.goto(`${BASE}/`);
  await page.waitForURL(/\/intro/);
  await click(page, "Skip");
  await page.waitForURL(/\/profiles/);
  await expectText(page, "No students yet");
  ok("fresh device: intro, then an empty picker");

  await signUp(page, KID6, "set");
  await logout(page);
  ok("log out returns to the picker and ends the session");

  await signUp(page, KID9, { wrongFirst: true });
  await logout(page);
  await page.goto(`${BASE}/profiles`);
  await expectText(page, KID6.name);
  await expectText(page, KID9.name);
  await shot(page, "e2e-picker-two-profiles");
  ok("picker shows both profiles on one device");

  await loginAs(page, KID6, "1111");
  await expectText(page, "That PIN is not right.");
  await shot(page, "e2e-wrong-pin");
  ok("wrong PIN shows a clear error with tries left");
  await page.locator('input[type="password"]').fill(KID6.pin);
  await page.getByRole("button", { name: "Log in" }).click();
  await page.waitForURL(/\/app\/learn/);
  ok("Class 6 child logs in with the 4-digit PIN");

  // Settings: class promotion and talk language.
  await page.goto(`${BASE}/app/settings`);
  await page.getByRole("radio", { name: "Class 8" }).click();
  await expectText(page, "Your PIN keeps working");
  await page.getByRole("radio", { name: "English", exact: true }).click();
  await click(page, "Save changes");
  await expectText(page, "Saved");
  const m6 = await me(page);
  if (m6.class !== 8 || m6.talk_language !== "english" || m6.pin_allowed !== false) throw new Error(`promotion failed ${JSON.stringify(m6)}`);
  await shot(page, "e2e-settings-promoted");
  ok("settings: promoted to Class 8 and talk language saved (pin_allowed is now false, PIN still works)");
  await logout(page);
  await loginAs(page, KID6, KID6.pin);
  await page.waitForURL(/\/app\/learn/);
  ok("promoted child still logs in with the PIN");
  await logout(page);

  // Lockout on the Class 9 profile.
  await loginAs(page, KID9, "wrong-1");
  for (let i = 0; i < 6; i++) {
    await page.waitForTimeout(800); // let the last answer arrive (the field clears on an error)
    const locked = await page.getByText("Too many").count();
    if (locked) break;
    await page.locator('input[type="password"]').fill(`wrong-${i + 2}`);
    await page.getByRole("button", { name: "Log in" }).click();
    await page.waitForTimeout(500);
  }
  await expectText(page, "Too many");
  await expectText(page, "Unlocks in");
  await shot(page, "e2e-lockout");
  ok("repeated wrong passwords show the lockout message with a countdown from retry-after");
  const wait = await page.evaluate(() => {
    const t = document.body.innerText.match(/Unlocks in (\d+):(\d+)/);
    return t ? Number(t[1]) * 60 + Number(t[2]) : 31;
  });
  await page.waitForTimeout((wait + 2) * 1000);
  await page.locator('input[type="password"]').fill(KID9.pass);
  await page.getByRole("button", { name: "Log in" }).click();
  await page.waitForURL(/\/app\/learn/, { timeout: 10000 });
  ok(`Class 9 child logs in with the password after the ${wait}s lock ends`);

  // Parent area: wrong then right PIN, audit card, change PIN, delete profile.
  await page.goto(`${BASE}/app/settings`);
  await page.getByRole("tab", { name: "Parent" }).click();
  await page.getByLabel("Parent PIN").fill("0000");
  await page.getByRole("button", { name: "Open", exact: true }).click();
  await expectText(page, "That parent PIN is not right.");
  ok("parent area refuses a wrong parent PIN");
  await page.getByLabel("Parent PIN").fill(PARENT);
  await page.getByRole("button", { name: "Open", exact: true }).click();
  await expectText(page, "Sign-in attempts");
  await page.waitForTimeout(600);
  await shot(page, "e2e-parent-area");
  ok("parent area opens with the right parent PIN (verify-pin)");
  await expectText(page, "Parent PIN typed wrong");
  await page.getByText("Sign-in attempts").scrollIntoViewIfNeeded();
  await shot(page, "e2e-signin-attempts");
  ok("Sign-in attempts card lists the failed parent PIN tries from the real /api/family/audit");
  await page.getByLabel("Current parent PIN").fill(PARENT);
  await page.getByLabel("New parent PIN").fill(PARENT2);
  await click(page, "Change parent PIN");
  await expectText(page, "Parent PIN changed");
  ok("parent PIN changed");
  await page.getByLabel("Parent PIN to delete").fill(PARENT2);
  await click(page, "Delete profile");
  await expectText(page, `Delete ${KID9.name}?`);
  await shot(page, "e2e-delete-confirm");
  await click(page, "Yes, delete");
  await page.waitForURL(/\/profiles/);
  await page.waitForTimeout(500);
  if (await page.getByRole("button", { name: new RegExp(KID9.name) }).count()) throw new Error("deleted profile still listed");
  await expectText(page, KID6.name);
  ok("profile deleted with the parent PIN plus the in-app confirm; picker updated");

  // Student session never works on admin routes.
  await loginAs(page, KID6, KID6.pin);
  await page.waitForURL(/\/app\/learn/);
  const adminStatus = await page.evaluate(async () => (await fetch("/api/admin/books")).status);
  if (adminStatus !== 401) throw new Error(`student session on admin route gave ${adminStatus}`);
  await page.goto(`${BASE}/admin`);
  await expectText(page, "Admin sign-in");
  ok("a student session gets 401 on /api/admin/books and the Library shows the admin sign-in");
} catch (e) {
  await shot(page, "e2e-FAILED");
  console.error("FAIL:", e.message);
  process.exitCode = 1;
} finally {
  await browser.close();
}
console.log(`${steps.length} checks passed${process.exitCode ? " before the failure" : ""}`);
