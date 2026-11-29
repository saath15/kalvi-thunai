// The conversation thread: a pure reducer over the voice socket's messages (captions, tts, orb,
// teaching) plus local actions for typed questions and their answer cards.
import { parseCard, type AnswerCard } from "@/lib/card";

/** Something the voice put on a list while talking. */
export interface AddedItem {
  kind: "todo" | "note";
  id: number;
  title: string;
  due?: string | null;
  todo_kind?: string;
}

export interface TaughtPoint {
  point: string;
  status: "covered" | "partly" | "missing";
}

export type ChatMsg =
  | { id: string; role: "student"; text: string; via: "voice" | "typed" }
  // one bubble per spoken line: `line` is the server's id for it, `captioned` means the server sent
  // the line's words (then `sentences` holds the latest of them), `done` that its sound has ended
  | { id: string; role: "thunai"; kind: "speech"; sentences: string[]; open: boolean; stopped?: boolean; line?: string; captioned?: boolean; done?: boolean }
  | { id: string; role: "thunai"; kind: "card"; question: string; card: AnswerCard | null; pending: boolean; error?: string | null; refusal?: string | null; fromVoice?: boolean }
  | { id: string; role: "thunai"; kind: "teach"; topic: string; state: "listening" | "done"; points: TaughtPoint[] }
  | { id: string; role: "thunai"; kind: "notice"; code: string; text: string }
  | { id: string; role: "thunai"; kind: "ended" }
  | { id: string; role: "thunai"; kind: "added"; item: AddedItem; undone: boolean };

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
  | { type: "local.undone"; id: string }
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

type Speech = Extract<ChatMsg, { kind: "speech" }>;
const isSpeech = (m: ChatMsg | undefined): m is Speech => !!m && m.role === "thunai" && m.kind === "speech";

/** Where the bubble of a line still being spoken is (it may sit just above the student's words). */
function lineAt(s: ChatState, line: string): number {
  for (let i = s.messages.length - 1; line && i >= 0 && i >= s.messages.length - 6; i--) {
    const m = s.messages[i];
    if (isSpeech(m) && m.line === line && !m.done) return i;
  }
  return -1;
}

const put = (s: ChatState, at: number, m: ChatMsg): ChatState => ({ ...s, messages: [...s.messages.slice(0, at), m, ...s.messages.slice(at + 1)] });

function newSpeech(s: ChatState, text: string, line: string, captioned: boolean): ChatState {
  const s1 = closeSpeech(s);
  const n = s1.seq + 1;
  const bubble: Speech = { id: `t${n}`, role: "thunai", kind: "speech", sentences: [text], open: true, line: line || undefined, captioned };
  return { ...s1, seq: n, thinking: false, messages: [...s1.messages, bubble] };
}

/** A caption holds the whole line so far, so it replaces what the line's bubble showed. */
function captionThunai(s: ChatState, text: string, line: string): ChatState {
  if (!text) return s;
  let at = lineAt(s, line);
  const last = s.messages[s.messages.length - 1];
  if (at < 0 && isSpeech(last) && last.open && (!line || !last.line)) at = s.messages.length - 1;
  if (at < 0) return newSpeech(s, text, line, true);
  const m = s.messages[at] as Speech;
  return { ...put(s, at, { ...m, sentences: [text], captioned: true, line: m.line || line || undefined }), thinking: false };
}

/** The sound of a sentence starts. Its words are added only to a line that no caption has described. */
function spokenThunai(s: ChatState, text: string, line: string): ChatState {
  if (!text) return s;
  let at = lineAt(s, line);
  const last = s.messages[s.messages.length - 1];
  if (at < 0 && isSpeech(last) && last.open && (!line || !last.line)) at = s.messages.length - 1;
  if (at < 0) return newSpeech(s, text, line, false);
  const m = s.messages[at] as Speech;
  if (m.captioned || m.sentences.includes(text)) return s;
  return { ...put(s, at, { ...m, sentences: [...m.sentences, text] }), thinking: false };
}

function closeSpeech(s: ChatState, stopped = false): ChatState {
  const last = s.messages[s.messages.length - 1];
  if (!isSpeech(last) || !last.open) return s;
  return put(s, s.messages.length - 1, { ...last, open: false, stopped: stopped || last.stopped });
}

/** A line's sound is over (or was cut): nothing that arrives later belongs to its bubble. */
function endSpeech(s: ChatState, line: string, stopped = false): ChatState {
  let at = lineAt(s, line);
  const last = s.messages[s.messages.length - 1];
  if (at < 0 && isSpeech(last) && last.open) at = s.messages.length - 1;
  if (at < 0) return s;
  const m = s.messages[at] as Speech;
  return put(s, at, { ...m, open: false, done: true, stopped: stopped || m.stopped });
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
      if (a.kind === "app") return trim(captionThunai(s, str(a.text), str(a.id)));
      return s;
    }
    case "tts.start":
      return trim(spokenThunai(s, str(a.text), str(a.id)));
    case "tts.end":
      return a.last ? endSpeech(s, str(a.id)) : s;
    case "tts.stopped":
      return endSpeech(s, str(a.id), true);
    case "hello": // a new connection counts its lines afresh
      return { ...s, messages: s.messages.map((m) => (isSpeech(m) && !m.done ? { ...m, open: false, done: true } : m)) };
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
    case "data.added": {
      const item = a.item as Partial<AddedItem> | undefined;
      if (!item || (item.kind !== "todo" && item.kind !== "note") || typeof item.id !== "number") return s;
      const n = s.seq + 1;
      const added: ChatMsg = { id: `a${n}`, role: "thunai", kind: "added", undone: false, item: { kind: item.kind, id: item.id, title: str(item.title), due: str(item.due) || null, todo_kind: str(item.todo_kind) || undefined } };
      return trim({ ...s, seq: n, messages: [...s.messages, added] });
    }
    case "local.undone":
      return { ...s, messages: s.messages.map((m) => (m.id === a.id && m.role === "thunai" && m.kind === "added" ? { ...m, undone: true } : m)) };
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
