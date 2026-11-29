// The structured ANSWER CARD for doubts (POST /api/explain). The UI renders this JSON with React
// components only (text nodes, never HTML). Validation is strict; an invalid card gets one retry,
// then a plain-text fallback card so the student still sees an answer.

export type CardLevel = 1 | 2 | 3 | 4;
export const LEVEL_LABEL: Record<CardLevel, string> = { 1: "Simple", 2: "Simpler", 3: "Simplest", 4: "Basics" };
const LEVEL_BY_NAME: Record<string, CardLevel> = { book: 1, everyday: 2, child: 3, break_down: 4 };

export type CardSource =
  | { kind: "book"; page: number; title?: string }
  | { kind: "web"; title: string; url: string; host: string };

export interface KeyTerm {
  en: string;
  ta: string;
}

export interface AnswerCard {
  title: string;
  short_answer: string;
  steps: string[];
  example: string | null;
  key_terms: KeyTerm[];
  remember_line: string | null;
  check_question: string | null;
  sources: CardSource[];
  level: CardLevel;
  /** Book figures for this answer (same-origin or https images), shown with their page. */
  figures?: { url: string; page?: number | null; caption?: string | null }[];
  /** Set on the plain-text fallback card (the structured card could not be read). */
  fallback?: boolean;
}

export type CardResult = { ok: true; card: AnswerCard } | { ok: false; error: string };

const isStr = (v: unknown): v is string => typeof v === "string";
const clean = (v: unknown, max: number): string | null => {
  if (!isStr(v)) return null;
  const s = v.replace(/\s+/g, " ").trim();
  return s ? s.slice(0, max) : null;
};

/** Only http(s) links leave the app; anything else (javascript:, data:, ...) is dropped. */
export function safeLink(url: unknown): { url: string; host: string } | null {
  if (!isStr(url)) return null;
  try {
    const u = new URL(url);
    if (u.protocol !== "https:" && u.protocol !== "http:") return null;
    return { url: u.toString(), host: u.hostname.replace(/^www\./, "") };
  } catch {
    return null;
  }
}

function parseSource(raw: unknown): CardSource | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const page = typeof r.page === "number" ? r.page : Number(r.page);
  if ((r.kind === "book" || r.kind === undefined) && Number.isInteger(page) && page >= 1 && page < 2000) {
    return { kind: "book", page, ...(clean(r.title, 120) ? { title: clean(r.title, 120)! } : {}) };
  }
  if (r.kind === "web" || r.url) {
    const link = safeLink(r.url);
    const title = clean(r.title, 140);
    if (link && title) return { kind: "web", title, url: link.url, host: clean(r.host, 80) ?? link.host };
  }
  return null;
}

/** Validates the card JSON. Exported for tests. */
export function parseCard(raw: unknown): CardResult {
  const body = raw && typeof raw === "object" && "card" in (raw as object) ? (raw as { card: unknown }).card : raw;
  if (!body || typeof body !== "object") return { ok: false, error: "not an object" };
  const r = body as Record<string, unknown>;
  const title = clean(r.title, 120);
  const short = clean(r.short_answer, 800);
  if (!title) return { ok: false, error: "title missing" };
  if (!short) return { ok: false, error: "short_answer missing" };
  if (r.steps !== undefined && !Array.isArray(r.steps)) return { ok: false, error: "steps must be a list" };
  const steps = (Array.isArray(r.steps) ? r.steps : []).map((s) => clean(isStr(s) ? s : (s as { text?: unknown })?.text, 400)).filter((s): s is string => !!s).slice(0, 8);
  if (r.key_terms !== undefined && !Array.isArray(r.key_terms)) return { ok: false, error: "key_terms must be a list" };
  const key_terms = (Array.isArray(r.key_terms) ? r.key_terms : [])
    .map((k) => {
      const o = (k ?? {}) as Record<string, unknown>;
      const en = clean(o.en ?? o.term, 60);
      const ta = clean(o.ta ?? o.meaning_ta ?? o.meaning, 160);
      return en ? { en, ta: ta ?? "" } : null;
    })
    .filter((k): k is KeyTerm => !!k)
    .slice(0, 8);
  const sources = (Array.isArray(r.sources) ? r.sources : []).map(parseSource).filter((s): s is CardSource => !!s).slice(0, 6);
  let level: CardLevel = 1;
  const lv = typeof r.level === "number" ? r.level : LEVEL_BY_NAME[String(r.level_name ?? r.level ?? "")];
  if (lv === 1 || lv === 2 || lv === 3 || lv === 4) level = lv;
  else if (r.level !== undefined && r.level_name === undefined) return { ok: false, error: "level must be 1 to 4" };
  return {
    ok: true,
    card: {
      title,
      short_answer: short,
      steps,
      example: clean(r.example, 500) ?? clean((r.example as { text?: unknown } | null)?.text, 500),
      key_terms,
      remember_line: clean(r.remember_line, 240),
      check_question: clean(r.check_question, 240),
      sources,
      level,
      figures: (Array.isArray(r.figures) ? r.figures : [])
        .map((f: { url?: unknown; page?: unknown; caption?: unknown }) => {
          const url = typeof f?.url === "string" && /^\/[^/]/.test(f.url) ? f.url : safeLink(f?.url)?.url;
          return url ? { url, page: typeof f.page === "number" ? f.page : null, caption: clean(f.caption, 140) } : null;
        })
        .filter((f): f is { url: string; page: number | null; caption: string | null } => !!f)
        .slice(0, 3),
    },
  };
}

/** Pulls readable text out of anything (for the fallback card). */
export function plainText(raw: unknown, depth = 0): string[] {
  if (depth > 4 || raw == null) return [];
  if (isStr(raw)) return raw.trim() ? [raw.trim()] : [];
  if (Array.isArray(raw)) return raw.flatMap((x) => plainText(x, depth + 1));
  if (typeof raw === "object") {
    const o = raw as Record<string, unknown>;
    const pref = ["short_answer", "sentences", "text", "answer", "steps", "example"];
    const keys = [...pref.filter((k) => k in o), ...Object.keys(o).filter((k) => !pref.includes(k) && !["url", "level", "level_name", "kind", "id", "chunk_id"].includes(k))];
    return keys.flatMap((k) => plainText(o[k], depth + 1));
  }
  return [];
}

export function fallbackCard(question: string, raw: unknown): AnswerCard {
  const lines = plainText(raw).slice(0, 6);
  return {
    title: question.slice(0, 120) || "Answer",
    short_answer: lines.join(" ").slice(0, 800) || "Sorry, I could not show this answer properly. Please ask again.",
    steps: [],
    example: null,
    key_terms: [],
    remember_line: null,
    check_question: null,
    sources: [],
    level: 1,
    fallback: true,
  };
}

/** Fetch, validate, retry once on an invalid card, then fall back to a plain-text card. */
export async function getCardWithRetry(question: string, fetchRaw: () => Promise<unknown>): Promise<{ card: AnswerCard; raw: unknown; tries: number }> {
  let raw: unknown = await fetchRaw();
  let r = parseCard(raw);
  if (r.ok) return { card: r.card, raw, tries: 1 };
  raw = await fetchRaw();
  r = parseCard(raw);
  if (r.ok) return { card: r.card, raw, tries: 2 };
  return { card: fallbackCard(question, raw), raw, tries: 2 };
}

/** The lines spoken for this card, in order (to reveal the reply sentence by sentence). */
export const spokenLines = (c: AnswerCard): string[] =>
  [c.short_answer, ...c.steps, c.example, c.remember_line, c.check_question].filter((x): x is string => !!x);
