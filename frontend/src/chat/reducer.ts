// The conversation thread: a pure reducer over the voice socket's messages (captions, tts, orb,
// teaching) plus local actions for typed questions and their answer cards.
import { parseCard, type AnswerCard } from "@/lib/card";

export interface TaughtPoint {
  point: string;
  status: "covered" | "partly" | "missing";
}

export type ChatMsg =
  | { id: string; role: "student"; text: string; via: "voice" | "typed" }
  | { id: string; role: "thunai"; kind: "speech"; sentences: string[]; open: boolean; stopped?: boolean }
  | { id: string; role: "thunai"; kind: "card"; question: string; card: AnswerCard | null; pending: boolean; error?: string | null; refusal?: string | null; fromVoice?: boolean }
  | { id: string; role: "thunai"; kind: "teach"; topic: string; state: "listening" | "done"; points: TaughtPoint[] }
  | { id: string; role: "thunai"; kind: "notice"; code: string; text: string }
  | { id: string; role: "thunai"; kind: "ended" };

export interface ChatState {
  messages: ChatMsg[];
  /** Live words of the utterance being spoken (not yet final). */
  partial: string;
  /** Thunai is preparing a reply (orb thinking): show typing dots. */
  thinking: boolean;
  /** Was each recent final mostly English (Latin letters)? Newest last, at most 4. */
  recentEnglish: boolean[];
  seq: number;
}

export const initialChat: ChatState = { messages: [], partial: "", thinking: false, recentEnglish: [], seq: 0 };

export type ChatAction =
  | { type: "local.ask"; text: string; id?: string }
  | { type: "local.card"; id: string; card: AnswerCard | null; refusal?: string | null }
  | { type: "local.cardPending"; id: string }
  | { type: "local.cardError"; id: string; error: string }
  | { type: "local.clear" }
  | ({ type: string } & Record<string, unknown>);

const TAMIL = /[஀-௿]/g;
const LATIN = /[A-Za-z]/g;
/** True when the text is mostly Latin letters (an English utterance). Exported for tests. */
export function isMostlyEnglish(text: string): boolean {
  const ta = (text.match(TAMIL) || []).length;
  const en = (text.match(LATIN) || []).length;
  return en > 0 && en >= ta * 2;
}

/** Partials of a student who has been speaking English come out of the Tamil STT as Tamil
 *  letters. Show typing dots for them instead of a wrong-script line. */
export function showPartialAsDots(s: ChatState): boolean {
  const last = s.recentEnglish.slice(-2);
  return last.length > 0 && last.every(Boolean);
}

const str = (v: unknown) => (typeof v === "string" ? v.trim() : "");
const statusOf = (v: unknown): TaughtPoint["status"] => (v === "covered" || v === "partly" ? v : "missing");

function appendThunai(s: ChatState, text: string): ChatState {
  if (!text) return s;
  const last = s.messages[s.messages.length - 1];
  if (last && last.role === "thunai" && last.kind === "speech" && last.open) {
    if (last.sentences.includes(text)) return s; // the caption and the audio of one line
    const next = { ...last, sentences: [...last.sentences, text] };
    return { ...s, thinking: false, messages: [...s.messages.slice(0, -1), next] };
  }
  const id = `t${s.seq + 1}`;
  return { ...s, seq: s.seq + 1, thinking: false, messages: [...s.messages, { id, role: "thunai", kind: "speech", sentences: [text], open: true }] };
}

function closeSpeech(s: ChatState, stopped = false): ChatState {
  const last = s.messages[s.messages.length - 1];
  if (!last || last.role !== "thunai" || last.kind !== "speech" || !last.open) return s;
  return { ...s, messages: [...s.messages.slice(0, -1), { ...last, open: false, stopped: stopped || last.stopped }] };
}

const MAX_MESSAGES = 200;
const trim = (s: ChatState): ChatState => (s.messages.length > MAX_MESSAGES ? { ...s, messages: s.messages.slice(-MAX_MESSAGES) } : s);

export function chatReducer(s: ChatState, a: ChatAction): ChatState {
  switch (a.type) {
    case "local.clear":
      return initialChat;
    case "local.ask": {
      const text = str(a.text);
      if (!text) return s;
      const n = s.seq + 1;
      const s1 = closeSpeech(s);
      return trim({
        ...s1,
        seq: n + 1,
        messages: [
          ...s1.messages,
          { id: `s${n}`, role: "student", text, via: "typed" },
          { id: typeof a.id === "string" && a.id ? a.id : `c${n}`, role: "thunai", kind: "card", question: text, card: null, pending: true },
        ],
      });
    }
    case "local.cardPending":
      return { ...s, messages: s.messages.map((m) => (m.id === a.id && m.role === "thunai" && m.kind === "card" ? { ...m, pending: true, error: null } : m)) };
    case "local.card":
      return { ...s, messages: s.messages.map((m) => (m.id === a.id && m.role === "thunai" && m.kind === "card" ? { ...m, card: (a.card as AnswerCard) ?? null, pending: false, error: null, refusal: (a.refusal as string) ?? null, fromVoice: false } : m)) };
    case "local.cardError":
      return { ...s, messages: s.messages.map((m) => (m.id === a.id && m.role === "thunai" && m.kind === "card" ? { ...m, pending: false, error: str(a.error) } : m)) };

    case "caption": {
      if (a.kind === "partial") return { ...s, partial: str(a.text) };
      if (a.kind === "final") {
        const text = str(a.text);
        if (!text) return { ...s, partial: "" };
        const n = s.seq + 1;
        const s1 = closeSpeech(s);
        return trim({
          ...s1,
          seq: n,
          partial: "",
          recentEnglish: [...s.recentEnglish, isMostlyEnglish(text)].slice(-4),
          messages: [...s1.messages, { id: `s${n}`, role: "student", text, via: "voice" }],
        });
      }
      if (a.kind === "app") return trim(appendThunai(s, str(a.text)));
      return s;
    }
    case "tts.start":
      return trim(appendThunai(s, str(a.text)));
    case "tts.end":
      return a.last ? closeSpeech(s) : s;
    case "tts.stopped":
      return closeSpeech(s, true);
    case "orb":
      return { ...s, thinking: a.state === "thinking" };
    case "talk.card": {
      // A book card the voice put on screen (units, a unit, a section).
      const p = parseCard(a.card);
      if (!p.ok) return s;
      const last = [...s.messages].reverse().find((m) => m.role === "thunai" && m.kind === "card");
      if (last && last.role === "thunai" && last.kind === "card" && last.fromVoice && last.card?.title === p.card.title) return s; // opened again
      const n = s.seq + 1;
      return trim({ ...s, seq: n, messages: [...s.messages, { id: `v${n}`, role: "thunai", kind: "card", question: p.card.title, card: p.card, pending: false, fromVoice: true }] });
    }
    case "talk.teach": {
      // The student is teaching: say so once; when they finish, the same note lists what came through.
      const state = a.state === "done" ? "done" : "listening";
      const topic = str(a.topic);
      const points: TaughtPoint[] = (Array.isArray(a.points) ? a.points : [])
        .map((x: Record<string, unknown>) => ({ point: str(x.point), status: statusOf(x.status) }))
        .filter((x: TaughtPoint) => x.point);
      const at = s.messages.map((m) => m.role === "thunai" && m.kind === "teach" && m.state === "listening").lastIndexOf(true);
      if (at >= 0) {
        const next = { ...(s.messages[at] as Extract<ChatMsg, { kind: "teach" }>), state, points } as ChatMsg;
        return { ...s, messages: [...s.messages.slice(0, at), next, ...s.messages.slice(at + 1)] };
      }
      const s1 = closeSpeech(s);
      const n = s1.seq + 1;
      return trim({ ...s1, seq: n, messages: [...s1.messages, { id: `h${n}`, role: "thunai", kind: "teach", topic, state, points }] });
    }
    case "session.ended": {
      const s1 = closeSpeech(s);
      const n = s1.seq + 1;
      return trim({ ...s1, seq: n, thinking: false, partial: "", messages: [...s1.messages, { id: `e${n}`, role: "thunai", kind: "ended" }] });
    }
    case "notice": {
      if (a.code !== "backup_voice") return s;
      const n = s.seq + 1;
      return { ...s, seq: n, messages: [...s.messages, { id: `n${n}`, role: "thunai", kind: "notice", code: "backup_voice", text: "Switched to the backup voice." }] };
    }
    default:
      return s;
  }
}
