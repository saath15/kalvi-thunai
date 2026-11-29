// Home layout check at 375, 1024 (about an 880 px column), 1366 and 1920: no card overlaps another,
// nothing sticks out of its card (quick actions inside the hero), no card is more than 25% empty
// inside, no clipped text, and on laptops the page fits the screen (no scroll at 1366x768 and up).
// Also: the subjects grid renders (coming-soon subjects muted, no Continue in them) and the three
// Home charts render: the friendly empty state for a brand-new student, real marks with history.
//   KT_URL=http://127.0.0.1:<port> SHOTS=dir node scripts/home-layout.mjs   (FRESH data dir, seeds nothing)
//   KT_SEEDED=1 KT_URL=... node scripts/home-layout.mjs   (server with KT_EVALUATION=1 KT_DEMO_FAMILIES=1:
//     signs in to a fictional demo-family student whose sample history comes from the server)
import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL;
const SEEDED = process.env.KT_SEEDED === "1";
const SHOTS = process.env.SHOTS || "home-layout";
const TAG = SEEDED ? "sample" : "new";
mkdirSync(SHOTS, { recursive: true });
const failures = [];
const note = (ok, text) => { console.log((ok ? "ok   " : "FAIL ") + text); if (!ok) failures.push(text); };
const browser = await chromium.launch({ channel: "chrome", headless: true });
let first = true;
let saved; // signed-in cookies, reused by the next contexts (one demo family per run)
const sizes = SEEDED ? [[375, 812], [1366, 768], [1920, 1080]] : [[375, 812], [1024, 768], [1366, 768], [1920, 1080]];
for (const [w, h] of sizes) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, ...(saved ? { storageState: saved } : {}) });
  const page = await ctx.newPage();
  const csp = [];
  page.on("console", (m) => { if (m.text().includes("Content Security Policy")) csp.push(m.text().slice(0, 160)); });
  await page.goto(`${BASE}/profiles`);
  if (first) {
    const ok = await page.evaluate(async (seeded) => {
      const H = { "Content-Type": "application/json" };
      await fetch("/api/evaluation/adult", { method: "POST", headers: H, body: JSON.stringify({ confirm: true }) }).catch(() => null);
      if (seeded) {
        const fam = await fetch("/api/evaluation/demo-family", { method: "POST", headers: H, body: "{}" });
        if (fam.status !== 201) return `demo family: ${fam.status}`;
        const kid = (await fam.json()).profiles.find((p) => p.display_name === "Kavya");
        const r = await fetch("/api/evaluation/demo-login", { method: "POST", headers: H, body: JSON.stringify({ profile_id: kid.id }) });
        return r.ok ? "" : `demo login: ${r.status}`;
      }
      if ((await fetch("/api/profiles", { method: "POST", headers: H, body: JSON.stringify({ display_name: "Kavya", class: 9, school: "Test School", board: "TN_STATE_BOARD", medium: "english", talk_language: "tanglish", avatar: "leaf", username: "kavyalayout", credential_type: "password", secret: "kavya-layout-9", parent_pin: "2580", parent_consent: true }) })).status === 201) return "";
      const r = await fetch("/api/login", { method: "POST", headers: H, body: JSON.stringify({ username: "kavyalayout", secret: "kavya-layout-9" }) });
      return r.ok ? "" : `login: ${r.status}`;
    }, SEEDED);
    if (ok) throw new Error(`sign in failed (${ok})`);
    saved = await ctx.storageState();
  }
  first = false;
  await page.goto(`${BASE}/app/home`);
  await page.getByRole("heading", { name: "Subjects" }).waitFor();
  await page.locator("[data-chart], [data-card] .animate-pulse").first().waitFor();
  await page.waitForTimeout(1200);
  await page.screenshot({ path: path.join(SHOTS, `home-${TAG}-${w}.png`), fullPage: true });
  const chartCard = page.locator("main [data-card]").filter({ has: page.getByRole("heading", { name: "How I'm doing" }) });
  if (await chartCard.count()) await chartCard.first().screenshot({ path: path.join(SHOTS, `charts-${TAG}-${w}.png`) });

  const c = await page.evaluate(() => {
    const charts = [...document.querySelectorAll("[data-chart]")].map((f) => ({
      title: f.getAttribute("data-chart"),
      empty: !!f.querySelector("[data-chart-empty]"),
      marks: f.querySelectorAll("svg rect, svg path, svg circle, svg polyline").length,
      label: f.querySelector("[role=img],[role=group]")?.getAttribute("aria-label") || "",
      caption: (f.querySelector("figcaption,[data-chart-empty]")?.textContent || "").trim(),
      toggle: !!f.querySelector("button[aria-pressed]"),
    }));
    const subjects = [...document.querySelectorAll("[data-subject]")].map((s) => {
      const st = getComputedStyle(s);
      return { id: s.getAttribute("data-subject"), available: s.getAttribute("data-available") === "true", dashed: st.borderTopStyle === "dashed", hasContinue: /Continue|Start here/.test(s.textContent || ""), ask: !!s.querySelector('a[href="/app/talk"]') };
    });
    return { charts, subjects };
  });
  note(c.charts.length === 3, `${w}px: 3 charts on Home (${c.charts.map((x) => x.title).join(", ")})`);
  for (const ch of c.charts) {
    if (SEEDED) note(!ch.empty && ch.marks > 0 && ch.label && ch.label === ch.caption && ch.toggle, `${w}px ${ch.title}: drawn from sample data, sentence "${ch.caption.slice(0, 70)}" is also its aria-label`);
    else note(ch.empty && /\w/.test(ch.caption), `${w}px ${ch.title}: friendly empty state "${ch.caption.slice(0, 60)}"`);
  }
  // The hero's "N ideas explained" and the ideas chart come from one source and agree; plurals;
  // the Continue title is in the profile's medium (no Tamil script as the title on English medium).
  const hc = await page.evaluate(async () => {
    const [charts, me] = await Promise.all([fetch("/api/progress/charts").then((r) => r.json()), fetch("/api/me").then((r) => r.json())]);
    const explained = charts.subjects.reduce((s, x) => s + (x.explained || 0), 0);
    const hero = (document.querySelector("main [data-card] h1")?.closest("section")?.textContent || "").match(/(\d+) (ideas?) explained/);
    const cont = [...document.querySelectorAll("main [data-card]")].find((c) => c.querySelector("h2")?.textContent === "Continue");
    const title = cont?.querySelector("button span.line-clamp-2")?.textContent || "";
    const text = document.querySelector("main")?.textContent || "";
    const today = [...document.querySelectorAll("main [data-card]")].find((c) => c.querySelector("h2")?.textContent === "Today");
    const todayFirst = today?.querySelector("li")?.textContent || "";
    return { explained, hero: hero ? [Number(hero[1]), hero[2]] : null, medium: me.medium, title: `${title} ${todayFirst}`.trim(), badPlural: /\b1 (ideas|minutes|sessions|days)\b/.test(text) };
  });
  note(!!hc.hero && hc.hero[0] === hc.explained, `${w}px: hero says ${hc.hero?.join(" ")} explained, charts say ${hc.explained}`);
  note(!!hc.hero && hc.hero[1] === (hc.hero[0] === 1 ? "idea" : "ideas") && !hc.badPlural, `${w}px: plurals read right ("1 idea", never "1 ideas")`);
  note(!hc.title || hc.medium === "tamil" || !/[஀-௿]/.test(hc.title), `${w}px: Continue and Today titles in the ${hc.medium || "english"} medium ("${hc.title.slice(0, 40)}")`);
  note(c.subjects.length >= 5, `${w}px: ${c.subjects.length} subjects shown`);
  const ready = c.subjects.filter((s) => s.available);
  note(ready.length > 0 && ready.every((s) => s.hasContinue && !s.dashed), `${w}px: subjects with a book show units to continue or start (${ready.map((s) => s.id).join(", ")})`);
  const soon = c.subjects.filter((s) => !s.available);
  note(soon.length > 0 && soon.every((s) => s.dashed && !s.hasContinue && s.ask), `${w}px: coming-soon subjects are muted with Ask Thunai anyway (${soon.map((s) => s.id).join(", ")})`);
  if (SEEDED && w === 1366) {
    const donut = page.locator('[data-chart="Strong and needs practice"] svg a').first();
    if (await donut.count()) {
      await donut.click();
      await page.waitForURL(/\/app\/revise\?bucket=/);
      note(true, `${w}px: a donut slice opens Revise for its bucket (${new URL(page.url()).search})`);
      await page.waitForTimeout(800);
      await page.screenshot({ path: path.join(SHOTS, `revise-bucket-${w}.png`) });
      await page.goto(`${BASE}/app/home`);
      await page.getByRole("heading", { name: "Subjects" }).waitFor();
      await page.waitForTimeout(1000);
    } else note(false, `${w}px: donut has slices to tap`);
  }
  const r = await page.evaluate(() => {
    const cards = [...document.querySelectorAll("main [data-card]")];
    const box = (el) => el.getBoundingClientRect();
    const out = { overlaps: [], outside: [], empty: [], clipped: [] };
    for (let i = 0; i < cards.length; i++)
      for (let j = i + 1; j < cards.length; j++) {
        const a = box(cards[i]), b = box(cards[j]);
        const x = Math.min(a.right, b.right) - Math.max(a.left, b.left), y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (x > 1 && y > 1) out.overlaps.push(`${i}x${j}`);
      }
    for (const [k, c] of cards.entries()) {
      const cb = box(c);
      const name = (c.querySelector("h1,h2")?.textContent || `card ${k}`).trim().slice(0, 24);
      let top = Infinity, bottom = -Infinity;
      for (const el of c.querySelectorAll("*")) {
        const b = box(el);
        if (!b.width || !b.height || getComputedStyle(el).position === "absolute") continue;
        const inScroller = (() => { for (let p = el.parentElement; p && p !== c; p = p.parentElement) { const ox = getComputedStyle(p).overflowX; if (ox === "auto" || ox === "scroll" || ox === "hidden") return true; } return false; })();
        if (!inScroller && (b.left < cb.left - 1 || b.right > cb.right + 1 || b.top < cb.top - 1 || b.bottom > cb.bottom + 1)) out.outside.push(`${name}: ${el.tagName.toLowerCase()} "${(el.textContent || "").trim().slice(0, 20)}"`);
        top = Math.min(top, b.top);
        bottom = Math.max(bottom, b.bottom);
      }
      const pad = 32;
      const inner = cb.height - pad;
      if (inner > 40 && bottom > top) {
        const empty = 1 - (bottom - top) / inner;
        if (empty > 0.25) out.empty.push(`${name} ${(empty * 100).toFixed(0)}% empty`);
      }
      for (const el of c.querySelectorAll("p,h1,h2,span,b")) {
        const st = getComputedStyle(el);
        if (el.classList.contains("sr-only")) continue; // screen-reader text is meant to be hidden
        if (st.overflow === "hidden" && el.scrollHeight > el.clientHeight + 2 && !/line-clamp|truncate/.test(el.className)) out.clipped.push(`${name}: "${el.textContent.trim().slice(0, 20)}"`);
      }
    }
    return { cards: cards.length, ...out, ratio: +(document.documentElement.scrollHeight / innerHeight).toFixed(2), overflowX: document.documentElement.scrollWidth > innerWidth };
  });
  note(r.overlaps.length === 0, `${w}px: ${r.cards} cards, no overlaps ${r.overlaps.join(" ")}`);
  note(r.outside.length === 0, `${w}px: nothing sticks out of its card ${[...new Set(r.outside)].slice(0, 3).join(" | ")}`);
  note(r.empty.length === 0, `${w}px: no card over 25% empty ${r.empty.join(" | ")}`);
  note(r.clipped.length === 0, `${w}px: no clipped text ${r.clipped.slice(0, 3).join(" | ")}`);
  note(!r.overflowX, `${w}px: no sideways scroll`);
  if (w >= 1366) note(r.ratio <= 1.0, `${w}x${h}: page fits the screen (${r.ratio}x)`);
  const chapters = await page.evaluate(() => document.querySelectorAll('main [data-card] a[href^="/app/lessons?subject="]').length);
  console.log(`     ${w}px: ${chapters} subject cards shown`);
  if (w === 1366 || w === 375) {
    for (const to of ["/app/home", "/app/lessons", "/app/exercises", "/app/history"]) {
      await page.goto(`${BASE}${to}`);
      await page.waitForTimeout(1200);
      await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
      await page.waitForTimeout(500);
      const hit = await page.evaluate(() => {
        const docks = [...document.querySelectorAll("[data-dock]")].filter((d) => d.getBoundingClientRect().height > 0);
        const blocks = [...document.querySelectorAll("main > div.grid *")].filter((el) => {
          const b = el.getBoundingClientRect();
          return b.height > 20 && b.width > 40 && !el.closest("[data-dock]") && !el.closest("[aria-hidden=true]") && getComputedStyle(el).position !== "fixed";
        });
        const last = blocks.sort((a, b) => b.getBoundingClientRect().bottom - a.getBoundingClientRect().bottom)[0];
        if (!last || !docks.length) return null;
        const l = last.getBoundingClientRect();
        for (const d of docks) {
          const r = d.getBoundingClientRect();
          if (l.bottom > r.top + 1 && l.top < r.bottom && l.right > r.left && l.left < r.right) return `overlaps the dock (${Math.round(l.bottom - r.top)} px)`;
        }
        return null;
      });
      note(!hit, `${w}px ${to}: the last card clears the dock at the bottom ${hit ?? ""}`);
    }
  }
  if (w === 1366 || w === 375) {
    // Progress: the growth line and the real mastery (sample students have some), or the empty state.
    await page.goto(`${BASE}/app/progress`);
    await page.locator("[data-chart]").first().waitFor();
    await page.waitForTimeout(1000);
    await page.screenshot({ path: path.join(SHOTS, `progress-${TAG}-${w}.png`), fullPage: true });
    const pr = await page.evaluate(() => ({
      leavesEmpty: /Your leaves grow here/.test(document.body.textContent || ""),
      topics: document.querySelectorAll("[data-mastery-topic]").length,
      line: !!document.querySelector('[data-chart="Ideas explained each week"] polyline'),
      lineEmpty: !!document.querySelector('[data-chart="Ideas explained each week"] [data-chart-empty]'),
      overflowX: document.documentElement.scrollWidth > innerWidth,
    }));
    if (SEEDED) note(!pr.leavesEmpty && pr.topics > 0 && pr.line, `${w}px /app/progress: ${pr.topics} topics of real mastery and the weekly line`);
    else note(pr.leavesEmpty && pr.lineEmpty, `${w}px /app/progress: empty state for a new student`);
    note(!pr.overflowX, `${w}px /app/progress: no sideways scroll`);
  }
  note(csp.length === 0, `${w}px: no Content-Security-Policy violations ${csp.slice(0, 2).join(" | ")}`);
  await ctx.close();
}
await browser.close();
console.log(failures.length ? `FAIL: ${failures.length}` : "PASS: Home layout");
if (failures.length) process.exit(1);
