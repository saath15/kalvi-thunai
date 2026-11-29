// Practising one book exercise with a friend (POST /api/exercises/check, docs/api-practice.md).
// The page state is a small reducer so every step (select, right, wrong, hint, retry,
// explanation, teach-back) is testable without a browser. No timer and no score anywhere.
import { request } from "./api";

export interface FigureRef { url: string; page: number }
export interface PractisedIdea { topic_id: string; idea_id: string; text: string; status: "covered" | "partly" | "missing" }

export interface CheckResult {
  verdict: "right" | "wrong" | "unsure";
  kind: "judged" | "help";
  celebrate_line: string;
  kind_line: string;
  why: string;
  hint: string;
  explanation: string;
  retry: boolean;
  teach_back_prompt: string;
  figure: FigureRef[];
  page: number | null;
  language: string;
  idea?: { topic_id: string; idea_id: string; text: string } | null;
  practised_today?: PractisedIdea[];
}

export interface CheckBody { unit_no: number; part_no: number; q_no: number; answer: string; try_no: 1 | 2; asked_help: boolean }

export const checkApi = (body: CheckBody) => request<CheckResult>("/api/exercises/check", { method: "POST", body });

export const LETTERS = ["a", "b", "c", "d"];

export type Phase =
  | "answering" // nothing sent yet for this question
  | "checking" // waiting for the friend
  | "right" // celebrated (maybe with an explanation)
  | "wrong" // a kind line after the first wrong try: Hint, Try again or Explain
  | "retry" // trying again (the hint shows once asked for)
  | "explained" // the explanation and the teach-back prompt
  | "unsure"; // the book gives no basis: how to think about it, no verdict

export interface PracticeState {
  phase: Phase;
  tryNo: 1 | 2;
  askedHelp: boolean;
  selected: number | null; // the option card picked (MCQ); a tap only highlights it
  text: string; // a typed or spoken answer (fill-in, short, long)
  tried: number[]; // option cards already tried (shown as "tried", never a red X)
  result: CheckResult | null;
  hintShown: boolean;
  error: string | null;
  teachBack: string | null; // what they said back after the explanation
  /** what the pending request asks for, so a failure can go back */
  pending: "answer" | "help" | "explain" | null;
  /** where a failed request goes back to */
  before: Phase;
}

export const initialPractice: PracticeState = {
  phase: "answering", tryNo: 1, askedHelp: false, selected: null, text: "", tried: [], result: null, hintShown: false,
  error: null, teachBack: null, pending: null, before: "answering",
};

export type PracticeAction =
  | { type: "select"; index: number }
  | { type: "type"; text: string }
  | { type: "submit" }
  | { type: "help" } // "I don't know": a hint first, then the explanation
  | { type: "hint" } // the Hint button: shows the hint already here, else asks for one
  | { type: "try_again" }
  | { type: "explain" } // the Explain button: the explanation now
  | { type: "result"; result: CheckResult }
  | { type: "failed"; message: string }
  | { type: "teach_back"; text: string }
  | { type: "reset" };

/** Can the student pick or type an answer now? */
export const canAnswer = (s: PracticeState) => s.phase === "answering" || s.phase === "retry";
/** Is the question still open (help and explanation can be asked for)? */
export const stillOpen = (s: PracticeState) => s.phase === "answering" || s.phase === "retry" || s.phase === "wrong";

const ask = (s: PracticeState, pending: "answer" | "help" | "explain"): PracticeState => ({ ...s, phase: "checking", error: null, pending, before: s.phase });

export function practiceReducer(s: PracticeState, a: PracticeAction): PracticeState {
  switch (a.type) {
    case "reset":
      return initialPractice;
    case "select":
      return canAnswer(s) ? { ...s, selected: a.index, error: null } : s;
    case "type":
      return canAnswer(s) ? { ...s, text: a.text, error: null } : s;
    case "submit":
      if (!canAnswer(s) || (s.selected == null && !s.text.trim())) return s;
      return ask(s, "answer");
    case "help":
      return stillOpen(s) ? ask(s, "help") : s;
    case "hint":
      if (!stillOpen(s)) return s;
      if (s.result?.hint) return { ...s, hintShown: true };
      return ask(s, "help");
    case "try_again":
      return s.phase === "wrong" ? { ...s, phase: "retry", selected: null, text: "" } : s;
    case "explain":
      return stillOpen(s) ? ask(s, "explain") : s;
    case "failed":
      return { ...s, phase: s.before, error: a.message, pending: null };
    case "teach_back":
      return { ...s, teachBack: a.text };
    case "result": {
      const r = a.result;
      const help = s.pending === "help" || s.pending === "explain" || r.kind === "help";
      const tried = s.pending === "answer" && s.selected != null && r.verdict === "wrong" ? [...new Set([...s.tried, s.selected])] : s.tried;
      const base = { ...s, result: r, pending: null, error: null, tried, askedHelp: s.askedHelp || help };
      if (r.verdict === "right") return { ...base, phase: "right" };
      if (r.retry && r.kind === "help") return { ...base, phase: "retry", hintShown: true };
      if (r.retry) return { ...base, phase: "wrong", tryNo: 2, hintShown: false };
      if (r.verdict === "unsure" && r.kind !== "help") return { ...base, phase: "unsure" };
      return { ...base, phase: "explained" };
    }
  }
}

/** The request for the pending step. */
export function bodyFor(s: PracticeState, at: { unit_no: number; part_no: number; q_no: number }): CheckBody {
  const q = { unit_no: at.unit_no, part_no: at.part_no, q_no: at.q_no };
  if (s.pending === "explain") return { ...q, answer: "", try_no: 2, asked_help: true };
  if (s.pending === "help") {
    // the first help is a hint; help after a hint (or after a wrong try) is the explanation
    const second = s.askedHelp || s.tryNo === 2;
    return { ...q, answer: "", try_no: second ? 2 : 1, asked_help: true };
  }
  const answer = s.selected != null ? LETTERS[s.selected] : s.text.trim().slice(0, 500);
  return { ...q, answer, try_no: s.tryNo, asked_help: s.askedHelp };
}

const ORDINALS: [RegExp, number][] = [
  [/\b(first|onnu|ondru|mudhal|muthal|modhal)\b|^one$|முதல்|ஒன்னு|ஒன்று/, 0],
  [/\b(second|two|rendu|irandu|randu)\b|இரண்டு|ரெண்டு/, 1],
  [/\b(third|three|moonu|munu|moondru)\b|மூணு|மூன்று/, 2],
  [/\b(fourth|four|naalu|nalu|naangu)\b|நாலு|நான்கு/, 3],
];
const HELP = /\b(help|hint|don'?t know|dont know|no idea|theriyala|theriyadhu|theriyaadhu|puriyala)\b|தெரியல|தெரியாது|புரியல/i;

const CHECK = /^(check|check it|check my answer|submit|done|sari paaru|check pannu|paaru)$/;

const norm = (t: string) => t.toLowerCase().normalize("NFC").replace(/[^\p{L}\p{N}\s]/gu, " ").replace(/\s+/g, " ").trim();

/** What a spoken (or typed) reply means for an MCQ: an option index, "check", a request for help,
 *  or nothing. "b", "option b", "second one", "rendu", or the option's own words all pick an
 *  option; picking never submits, "check" (or the button) does. */
export function matchSpoken(said: string, options: string[]): { kind: "option"; index: number } | { kind: "help" } | { kind: "check" } | null {
  const t = norm(said);
  if (!t) return null;
  if (HELP.test(said)) return { kind: "help" };
  if (CHECK.test(t)) return { kind: "check" };
  const n = options.length;
  const letter = t.match(/^(?:option\s+|answer\s+)?([a-d])(?:\s+(?:option|one))?$/) || t.match(/\b(?:option|answer)\s+([a-d])\b/);
  if (letter && LETTERS.indexOf(letter[1]) < n) return { kind: "option", index: LETTERS.indexOf(letter[1]) };
  const tamil = ["அ", "ஆ", "இ", "ஈ"].indexOf(t);
  if (tamil >= 0 && tamil < n) return { kind: "option", index: tamil };
  // the option's own words first (an option may itself contain a number word)
  const words = options.map(norm);
  const exact = words.findIndex((o) => o && (t === o || ` ${t} `.includes(` ${o} `)));
  if (exact >= 0) return { kind: "option", index: exact };
  for (const [re, i] of ORDINALS) if (i < n && re.test(t)) return { kind: "option", index: i };
  return null;
}

/** One dot per question in the part: done (right), tried, the current one, or still to do. */
export type Dot = "right" | "tried" | "current" | "todo";
export function dots(count: number, current: number, outcome: Record<number, "right" | "tried">): Dot[] {
  return Array.from({ length: count }, (_, i) => (i === current ? "current" : outcome[i] ?? "todo"));
}

/** Merge the ideas practised today, newest first, one row per idea. */
export function mergeIdeas(prev: PractisedIdea[], next: PractisedIdea[] | undefined): PractisedIdea[] {
  if (!next) return prev;
  const seen = new Set<string>();
  return [...next, ...prev].filter((i) => (seen.has(i.idea_id) ? false : (seen.add(i.idea_id), true))).slice(0, 12);
}
