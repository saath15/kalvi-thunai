import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";
import { chatReducer, initialChat, isMostlyEnglish, showPartialAsDots, type ChatAction, type ChatState } from "../src/chat/reducer";
import { cardFromExplain } from "../src/chat/ChatProvider";
import { AnswerCardView } from "../src/components/AnswerCard";
import { parseCard, safeLink } from "../src/lib/card";

const run = (a: ChatAction[], s: ChatState = initialChat) => a.reduce(chatReducer, s);

describe("chat thread reducer", () => {
  it("student finals on the right, Thunai's spoken line streams into one bubble", () => {
    const s = run([
      { type: "caption", kind: "partial", text: "naasa" },
      { type: "caption", kind: "final", text: "NASA enna?", utterance: 0 },
      { type: "orb", state: "thinking" },
      { type: "caption", kind: "app", text: "NASA oru space agency.", id: "s1" },
      { type: "tts.start", id: "s1", seq: 0, last: false, text: "NASA oru space agency." },
      { type: "tts.end", id: "s1", seq: 0, last: false },
      { type: "tts.start", id: "s1", seq: 1, last: false, text: "Adhu rocket anuppum." },
      { type: "tts.end", id: "s1", seq: 1, last: true },
    ]);
    expect(s.partial).toBe("");
    expect(s.thinking).toBe(false);
    expect(s.messages).toHaveLength(2);
    expect(s.messages[0]).toMatchObject({ role: "student", text: "NASA enna?", via: "voice" });
    expect(s.messages[1]).toMatchObject({ role: "thunai", kind: "speech", sentences: ["NASA oru space agency.", "Adhu rocket anuppum."], open: false });
  });

  it("a barge-in marks the bubble stopped, and the next line starts a new bubble", () => {
    const s = run([
      { type: "tts.start", text: "One." },
      { type: "tts.stopped", id: "s1", reason: "barge_in" },
      { type: "tts.start", text: "Two." },
    ]);
    expect(s.messages[0]).toMatchObject({ stopped: true, open: false });
    expect(s.messages[1]).toMatchObject({ sentences: ["Two."], open: true });
  });

  it("typed questions add a student bubble and a pending card that resolves", () => {
    let s = run([{ type: "local.ask", text: "  What is NASA? ", id: "ask1" }]);
    expect(s.messages[0]).toMatchObject({ role: "student", text: "What is NASA?", via: "typed" });
    expect(s.messages[1]).toMatchObject({ id: "ask1", kind: "card", pending: true });
    const card = parseCard({ title: "NASA", short_answer: "Space agency" });
    s = run([{ type: "local.card", id: "ask1", card: card.ok ? card.card : null }], s);
    expect(s.messages[1]).toMatchObject({ pending: false, card: { title: "NASA" } });
  });

  it("idea maps go inline and get greener with idea updates", () => {
    const s = run([
      { type: "lesson.idea_map", topic: { title_en: "NASA" }, page: 90, ideas: [{ idea_id: "i1", en: "one", status: "missing" }] },
      { type: "lesson.idea_update", idea_id: "i1", status: "covered" },
    ]);
    expect(s.messages[0]).toMatchObject({ kind: "ideas", page: 90, leaves: [{ id: "i1", status: "covered" }] });
  });

  it("English speakers get typing dots instead of Tamil-letter partials", () => {
    expect(isMostlyEnglish("what is photosynthesis")).toBe(true);
    expect(isMostlyEnglish("ஒளிச்சேர்க்கை என்றால் என்ன")).toBe(false);
    let s = run([{ type: "caption", kind: "final", text: "what is NASA" }]);
    expect(showPartialAsDots(s)).toBe(true);
    s = run([{ type: "caption", kind: "final", text: "நாசா என்ன செய்யும்" }], s);
    expect(showPartialAsDots(s)).toBe(false);
  });

  it("book cards from the voice (talk.card) go in the thread; invalid ones are dropped", () => {
    const s = run([
      { type: "talk.card", card: { title: "Unit 1: Measurement", short_answer: "Class 8 Science, page 1. 5 sections.", steps: ["1.1 Units"], sources: [{ kind: "book", page: 1 }], level: 1 } },
      { type: "talk.card", card: { short_answer: "no title" } },
    ]);
    expect(s.messages).toHaveLength(1);
    expect(s.messages[0]).toMatchObject({ kind: "card", fromVoice: true, question: "Unit 1: Measurement", card: { sources: [{ kind: "book", page: 1 }] } });
    const after = run([{ type: "local.card", id: s.messages[0].id, card: null }], s);
    expect(after.messages[0]).toMatchObject({ fromVoice: false });
  });

  it("distress becomes a Tele-MANAS notice", () => {
    const s = run([{ type: "lesson.distress", helpline: "14416", service: "Tele-MANAS" }]);
    expect(s.messages[0]).toMatchObject({ kind: "notice", code: "distress" });
  });
});

describe("answer card from /api/explain", () => {
  const good = { card: { title: "NASA", short_answer: "Space agency", steps: ["a", "b"], level: 2, example: { label: "Example", text: "like a bus depot" }, key_terms: [{ en: "rocket", ta: "ஏவுகணை" }] } };

  it("uses a valid card on the first try", async () => {
    const f = vi.fn().mockResolvedValue(good);
    const r = await cardFromExplain("q", f);
    expect(f).toHaveBeenCalledTimes(1);
    expect(r.card).toMatchObject({ title: "NASA", level: 2, example: "like a bus depot", steps: ["a", "b"] });
  });

  it("retries once on a malformed card, then falls back to plain text", async () => {
    const bad = { card: { title: "", short_answer: 5 }, sentences: ["NASA space agency."], citations: [{ page: 90 }] };
    const f = vi.fn().mockResolvedValue(bad);
    const r = await cardFromExplain("What is NASA?", f);
    expect(f).toHaveBeenCalledTimes(2);
    expect(r.card).toMatchObject({ fallback: true, title: "What is NASA?", short_answer: "NASA space agency.", sources: [{ kind: "book", page: 90 }] });
  });

  it("a malformed card that is fixed on retry is used", async () => {
    const f = vi.fn().mockResolvedValueOnce({ card: { title: "x" } }).mockResolvedValueOnce(good);
    expect((await cardFromExplain("q", f)).card).toMatchObject({ title: "NASA" });
  });

  it("no card at all: plain text from the sentences, no retry", async () => {
    const f = vi.fn().mockResolvedValue({ sentences: ["one.", "two."] });
    const r = await cardFromExplain("q", f);
    expect(f).toHaveBeenCalledTimes(1);
    expect(r.card?.short_answer).toBe("one. two.");
  });

  it("a distress refusal shows no card", async () => {
    expect(await cardFromExplain("q", async () => ({ refusal: "distress" }))).toEqual({ card: null, refusal: "distress" });
  });

  it("figures keep only same-origin or https images", () => {
    const p = parseCard({ title: "t", short_answer: "s", figures: [{ url: "javascript:alert(1)" }, { url: "/static/fig/1.png", page: 4 }, { url: "//evil.example/x.png" }, { url: "https://example.org/f.png" }] });
    expect(p.ok && p.card.figures?.map((f) => f.url)).toEqual(["/static/fig/1.png", "https://example.org/f.png"]);
  });

  it("only http(s) links survive", () => {
    expect(safeLink("javascript:alert(1)")).toBeNull();
    expect(safeLink("data:text/html,x")).toBeNull();
    expect(safeLink("https://ta.wikipedia.org/wiki/x")?.host).toBe("ta.wikipedia.org");
  });
});

describe("XSS stays text", () => {
  it("renders hostile strings as text, never as markup", () => {
    const evil = '<img src=x onerror="window.__pwned=1"><script>window.__pwned=2</script>';
    const p = parseCard({
      title: evil,
      short_answer: evil,
      steps: [evil],
      example: { text: evil },
      key_terms: [{ en: "<b>x</b>", ta: evil }],
      remember_line: evil,
      check_question: evil,
      sources: [{ kind: "web", title: evil, url: "javascript:alert(1)" }, { kind: "web", title: "ok", url: "https://example.org/a" }],
    });
    expect(p.ok).toBe(true);
    const { container } = render(<AnswerCardView card={p.ok ? p.card : (null as never)} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
    expect(container.textContent).toContain("<img src=x");
    const links = [...container.querySelectorAll("a")];
    expect(links).toHaveLength(1);
    expect(links[0].getAttribute("href")).toBe("https://example.org/a");
    expect(links[0].getAttribute("rel")).toBe("noopener noreferrer");
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
  });

  it("no source file uses dangerouslySetInnerHTML or innerHTML", () => {
    const root = path.resolve(__dirname, "../src");
    const files: string[] = [];
    const walk = (d: string) => {
      for (const f of readdirSync(d)) {
        const p = path.join(d, f);
        if (statSync(p).isDirectory()) walk(p);
        else if (/\.(tsx?|jsx?)$/.test(f)) files.push(p);
      }
    };
    walk(root);
    const hits = files.filter((f) => /dangerouslySetInnerHTML|\.innerHTML\s*=/.test(readFileSync(f, "utf8")));
    expect(hits).toEqual([]);
  });
});
