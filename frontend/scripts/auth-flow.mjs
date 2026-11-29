// The first-visit path with a real account: the evaluation confirmation, the login page, sign-up on
// one screen (timed), Home, log out, log in again, the parent's PIN, and a password reset with it.
//   KT_URL=http://127.0.0.1:<port> SHOTS=dir node scripts/auth-flow.mjs   (KT_EVALUATION=1 KT_DEMO_FAMILIES=1)
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const SHOTS = process.env.SHOTS || "auth-flow";
mkdirSync(SHOTS, { recursive: true });
const failures = [];
const note = (ok, text) => { console.log((ok ? "ok   " : "FAIL ") + text); if (!ok) failures.push(text); };
const browser = await chromium.launch({ channel: "chrome", headless: true });

for (const [w, h] of [[390, 844], [1366, 768]]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } });
  const page = await ctx.newPage();
  const errors = [];
  // no voice before sign-in: count any request for the microphone
  await page.addInitScript(() => {
    window.__micAsked = 0;
    const media = navigator.mediaDevices;
    if (media?.getUserMedia) {
      const real = media.getUserMedia.bind(media);
      media.getUserMedia = (c) => { window.__micAsked += 1; return real(c); };
    }
  });
  const noMic = async (where) => note((await page.locator("main svg.lucide-mic, form svg.lucide-mic").count()) === 0 && (await page.evaluate(() => window.__micAsked)) === 0, `${w}px ${where}: no microphone button and no permission asked`);
  page.on("pageerror", (e) => errors.push(e.message));
  const shot = (name) => page.screenshot({ path: path.join(SHOTS, `${name}-${w}.png`) });
  const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  await page.goto(`${BASE}/`); // as a judge arrives: a fresh browser, the gate, the intro
  await page.getByLabel("I am 18 or older").check();
  await page.getByRole("button", { name: "Continue" }).click();
  const skip = page.getByRole("button", { name: /skip/i });
  await skip.waitFor({ timeout: 15000 }).then(() => skip.click()).catch(() => undefined);
  await page.getByLabel("Your username").waitFor({ timeout: 15000 }); // nobody on this device: the login page
  await noMic("login");
  note(page.url().includes("/signin"), `${w}px: a new device lands on the login page`);
  await shot("login");
  const started = Date.now();
  await page.getByRole("button", { name: /Create an account|Pudhu account/ }).click();
  await noMic("sign-up");
  await page.locator("#su-name").fill("Meena Test");
  await page.getByRole("radio", { name: "9" }).click();
  await page.getByRole("radio", { name: w < 768 ? "English medium" : "Tamil medium" }).click();
  let username = "";
  for (let i = 0; i < 50 && username.length < 3; i++) { await page.waitForTimeout(100); username = await page.locator("#su-user").inputValue(); }
  await page.locator("#su-secret").fill("meena-pass-9");
  await page.locator('input[type="checkbox"]').check();
  await shot("signup");
  note(await fits(), `${w}px: sign-up has no sideways scroll`);
  const tall = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
  note(tall <= (w < 768 ? 260 : 60), `${w}px: sign-up is one short screen (${tall}px below the fold)`);
  await page.getByRole("button", { name: /Create account|Account create pannu/ }).click();
  await page.waitForURL(/\/app\/home/, { timeout: 15000 });
  note(true, `${w}px: account ${username} created, Home in ${((Date.now() - started) / 1000).toFixed(1)}s of filling`);
  await page.waitForTimeout(1200);
  await shot("home");
  await page.evaluate(() => fetch("/api/logout", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }));
  await page.goto(`${BASE}/signin`);
  await page.getByLabel("Your username").fill(username);
  await page.getByLabel("Password or PIN").fill("meena-pass-9");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL(/\/app\/home/);
  note(true, `${w}px: logged in again with the same account`);
  // the parent's area sets the PIN the first time
  await page.goto(`${BASE}/app/settings`);
  await page.getByRole("tab", { name: /Parent/ }).click();
  await page.getByLabel("Parent PIN", { exact: true }).fill("7301");
  await page.getByLabel("Parent PIN again").fill("7301");
  await shot("parent-first");
  await page.getByRole("button", { name: /Set PIN and open/ }).click();
  await page.getByText("Delete profile").first().waitFor({ timeout: 10000 });
  note(true, `${w}px: the parent PIN was set the first time and the parent area opened`);
  await page.evaluate(() => fetch("/api/logout", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }));
  await page.goto(`${BASE}/signin`);
  await page.getByLabel("Your username").fill(username);
  await page.getByRole("button", { name: /Forgot password|Password marandhucha/ }).click();
  await page.getByLabel("Parent PIN (4 numbers)").fill("7301");
  await page.getByLabel(/New password|Pudhu password/).fill("meena-new-77");
  await noMic("forgot password");
  await shot("reset");
  await page.getByRole("button", { name: /Save/ }).click();
  await page.waitForURL(/\/app\/home/);
  note(true, `${w}px: the parent PIN set a new password and signed in`);
  note(errors.length === 0, `${w}px: no page errors ${errors.slice(0, 2).join(" | ")}`);
  await ctx.close();
}
await browser.close();
console.log(failures.length ? `${failures.length} FAILED` : "all auth checks passed");
process.exit(failures.length ? 1 : 0);
