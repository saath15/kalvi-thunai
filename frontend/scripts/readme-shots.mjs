// Screenshots for the README, taken from a running server with KT_EVALUATION=1 and a FRESH data
// dir, using the fictional demo family only (Kavya and Arun, sample data). No keys needed.
//   KT_URL=http://127.0.0.1:<port> OUT=../docs/screenshots CHROME=<path to chrome> node scripts/readme-shots.mjs
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const base = process.env.KT_URL || "http://127.0.0.1:8766";
const out = path.resolve(process.env.OUT || "../docs/screenshots");
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ executablePath: process.env.CHROME, headless: true });

async function shoot(viewport, prefix) {
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const snap = async (name) => {
    await page.waitForTimeout(900);
    await page.screenshot({ path: path.join(out, `${prefix}-${name}.png`) });
  };
  await page.goto(base + "/profiles");
  await page.getByLabel("I am 18 or older").check();
  await snap("gate");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: /Try the demo family/ }).click();
  await page.getByText("Demo parent PIN").waitFor();
  await snap("profiles");
  await page.getByRole("button", { name: /Kavya/ }).click();
  await page.waitForURL(/\/app\//);
  await snap("home");
  for (const p of ["progress", "reports", "history", "coach"]) {
    await page.goto(base + "/app/" + p);
    await snap(p);
  }
  await ctx.close();
}

await shoot({ width: 390, height: 844 }, "phone");
await shoot({ width: 1366, height: 768 }, "laptop");
await browser.close();
console.log("saved to", out);
