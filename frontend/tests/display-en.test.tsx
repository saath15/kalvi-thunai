// Display language English: every page renders with no Tamil script outside elements marked
// data-bilingual-term (science terms and topic subtitles). The server fixtures below carry Tamil
// fields on purpose, the way the real API does.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const voiceStub = {
  state: "idle", level: 0, ready: true, partial: "", final: "", appCaption: "", hearing: false, connecting: false, keyNotSet: false,
  start: () => undefined, stop: () => undefined, interrupt: () => undefined, playClip: () => undefined, onMessage: () => () => undefined, send: () => undefined,
};
vi.mock("@/state/voice", () => ({ useVoiceState: () => voiceStub }));

const { SessionProvider } = await import("../src/state/session");
const { default: App } = await import("../src/App");
const { setStoredDisplay } = await import("../src/i18n");

const TA = /[஀-௿]/;
const ME = { id: 1, display_name: "Kavya", avatar: "leaf", class: 8, credential_type: "password", medium: "english", talk_language: "english", school: "Test School", username: "kavya" };
const topic = (n: number) => ({ id: `c8-${n}.1`, title_en: `Topic ${n}`, title_ta: `தலைப்பு ${n}`, chapter: n, chapter_title: `Unit ${n}`, page: n * 10 });
const FIXTURES: [RegExp, unknown][] = [
  [/^\/api\/session/, { authenticated: true, profile: ME }],
  [/^\/api\/features/, { keys: { voice: true, ai: true }, demo_mode: false }],
  [/^\/api\/evaluation$/, { enabled: false }],
  [/^\/api\/me$/, ME],
  [/^\/api\/profiles/, { profiles: [ME], family_has_parent_pin: true }],
  [/^\/api\/topics/, { topics: [topic(1), topic(2)] }],
  [/^\/api\/book\/units/, { units: [{ unit_no: 1, title: "Measurement", page: 1, has_pack: true }, { unit_no: 2, title: "Motion", page: 20, has_pack: false }] }],
  [/^\/api\/progress\/subjects/, { subjects: [
    { subject: "science", available: true, class: 8, units_total: 2, units_touched: 1, recent: [{ unit_no: 1, title: "Measurement", page: 1, topic_id: "c8-1.1", progress: 0.5, last_opened: 10 }], start_here: [] },
    { subject: "maths", available: false, units_total: 0, recent: [], start_here: [] },
  ] }],
  [/^\/api\/progress\/charts/, { today: "2026-11-29", streak: 1, week: Array.from({ length: 7 }, (_, i) => ({ date: `2026-11-${23 + i}`, day: "Mon", minutes: i, is_today: i === 6 })), week_minutes_total: 21, last_week_minutes: 5, subjects: [{ subject: "science", explained: 2, total: 40, available: true }], mastery: { strong: 1, getting_there: 1, needs_practice: 1 }, buckets: { strong: [{ topic_id: "c8-1.1", title: "Topic 1" }], getting_there: [], needs_practice: [] }, weekly: Array.from({ length: 6 }, (_, i) => ({ week_start: `2026-10-${19 + i}`, explained: i })) }],
  [/^\/api\/progress\/me/, { topics: [{ topic_id: "c8-1.1", title_en: "Topic 1", title_ta: "தலைப்பு 1", page: 10, strong: 1, total: 2, ideas: [{ idea_id: "a", idea_en: "An idea", idea_ta: "ஒரு கருத்து", score: 0.8, attempts: 1, band: "strong" }, { idea_id: "b", idea_en: "Another", idea_ta: "இன்னொன்று", score: 0.2, attempts: 1, band: "needs_practice" }] }] }],
  [/^\/api\/reports\/me\/summary/, { text: "You studied 21 minutes this week." }],
  [/^\/api\/reports\/me/, { period: "week", minutes: 21, sessions: 2, topics_taught: [], ideas: { covered: 1, partly: 1, missing: 1 }, gaps: { found: 0, fixed: 0 }, streak_days: 1, due_revisits: [{ topic_id: "c8-1.1", title_en: "Topic 1", title_ta: "தலைப்பு 1" }], next_topics: [{ topic_id: "c8-2.1", title_en: "Topic 2", title_ta: "தலைப்பு 2", page: 20 }], weakest: [{ idea_id: "b", idea_en: "Another", idea_ta: "இன்னொன்று", topic_title_en: "Topic 1" }], tips: [{ id: "t", en: "Teach it back once more.", ta: "இன்னொரு முறை சொல்லு." }] }],
  [/^\/api\/quiz/, { count: 1, source: "weak", questions: [{ id: "q1", type: "mcq", topic_id: "c8-1.1", topic_title_en: "Topic 1", topic_title_ta: "தலைப்பு 1", page: 10, prompt_en: "Which one?", prompt_ta: "எது?", options: [{ id: "a", text_en: "This", text_ta: "இது" }, { id: "b", text_en: "That", text_ta: "அது" }] }] }],
  [/^\/api\/todos/, { today: "2026-11-29", items: [{ id: -1, kind: "revision", title: "தலைப்பு 1", title_en: "Topic 1", topic_id: "c8-1.1", due: "2026-11-29", done: false, source: "revisit" }], checkins: [] }],
  [/^\/api\/coach/, { next_test: null, week: [{ date: "2026-11-29", items: [{ kind: "revise", topic_id: "c8-1.1", title_en: "Topic 1", title_ta: "தலைப்பு 1", minutes: 10 }] }], this_week: { minutes: 21, sessions: 2, ideas_covered: 1 } }],
  [/^\/api\/notes/, { notes: [] }],
  [/^\/api\/history/, { sessions: [] }],
  [/^\/api\/sessions/, { pinned: [], sessions: [], next_cursor: null }],
];

function mockFetch(signedIn: boolean) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input.toString();
    const path = url.replace(/^https?:\/\/[^/]+/, "");
    if (!signedIn && path.startsWith("/api/session")) return new Response(JSON.stringify({ authenticated: false }), { status: 200 });
    const hit = FIXTURES.find(([re]) => re.test(path));
    return hit ? new Response(JSON.stringify(hit[1]), { status: 200 }) : new Response(JSON.stringify({ detail: "Not Found" }), { status: 404 });
  }));
}

/** Tamil script in the page, outside data-bilingual-term elements (and outside inputs). */
function tamilOutsideTerms(root: HTMLElement): string[] {
  const out: string[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const text = n.textContent || "";
    if (!TA.test(text)) continue;
    if ((n.parentElement as HTMLElement | null)?.closest("[data-bilingual-term]")) continue;
    out.push(text.trim().slice(0, 40));
  }
  for (const el of root.querySelectorAll("[aria-label],[title],[placeholder]")) {
    for (const a of ["aria-label", "title", "placeholder"]) {
      const v = el.getAttribute(a) || "";
      if (TA.test(v) && !el.closest("[data-bilingual-term]")) out.push(`${a}: ${v.slice(0, 40)}`);
    }
  }
  return out;
}

async function show(path: string) {
  const r = render(<MemoryRouter initialEntries={[path]}><SessionProvider><App /></SessionProvider></MemoryRouter>);
  await act(async () => { await new Promise((res) => setTimeout(res, 2200)); }); // the launch splash, then the data
  return r;
}

beforeEach(() => {
  try { localStorage.setItem("kt.introSeen", "1"); } catch { /* jsdom */ }
  window.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false })) as unknown as typeof window.matchMedia;
  window.HTMLElement.prototype.scrollIntoView ??= function () {};
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const APP_ROUTES = ["/app/home", "/app/lessons", "/app/lessons?subject=maths", "/app/talk", "/app/doubt", "/app/revise", "/app/revise?bucket=strong", "/app/progress", "/app/reports", "/app/settings", "/app/todos", "/app/exercises", "/app/coach", "/app/notes", "/app/history", "/app/help"];

describe("display = English: no Tamil script outside bilingual terms", () => {
  for (const route of APP_ROUTES) {
    it(`signed in, ${route}`, async () => {
      mockFetch(true);
      const { container } = await show(route);
      expect(container.textContent?.length ?? 0).toBeGreaterThan(20);
      if (route === "/app/home") expect(container.textContent).toContain("Measurement"); // the fixtures did render
      expect(tamilOutsideTerms(document.body)).toEqual([]);
    }, 20000);
  }
  for (const route of ["/profiles", "/intro", "/signup", "/signin"]) {
    it(`before sign-in with EN picked, ${route}`, async () => {
      setStoredDisplay("en");
      mockFetch(false);
      await show(route);
      expect(tamilOutsideTerms(document.body)).toEqual([]);
    }, 20000);
  }
});

describe("display = Hindi: the app speaks Hindi, with no Tamil script outside bilingual terms", () => {
  for (const route of ["/app/home", "/app/lessons", "/app/settings", "/app/doubt"]) {
    it(`signed in with Hindi, ${route}`, async () => {
      const before = ME.talk_language;
      ME.talk_language = "hindi";
      try {
        mockFetch(true);
        await show(route);
        expect(document.body.textContent).toMatch(/[ऀ-ॿ]/);
        expect(tamilOutsideTerms(document.body)).toEqual([]);
      } finally {
        ME.talk_language = before;
      }
    }, 20000);
  }
});
