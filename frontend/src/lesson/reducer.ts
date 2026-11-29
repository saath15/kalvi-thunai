// Lesson state: a pure reducer over the server's lesson.* events (docs/ws-protocol.md, "Lesson")
// plus a few local actions. The screen renders only what this state says.

export type IdeaStatus = "covered" | "partly" | "missing";

export interface TopicCard {
  topic_id?: string;
  id?: string;
  title_en?: string;
  title_ta?: string;
  class?: number;
  klass?: number;
  page?: number;
  chapter?: number | string;
}

export interface IdeaState {
  id: string;
  en?: string;
  ta?: string;
  page?: number | null;
  status: IdeaStatus;
  first_status?: IdeaStatus | null;
  evidence?: string | null;
}

export interface StorySentence {
  index: number;
  text: string;
  idea_ids: string[];
}

export interface Explain {
  idea_id?: string | null;
  level?: number | null;
  level_name?: string | null;
  sentences: string[];
  steps: { index?: number; sentences: string[]; check?: string | null; about?: string | null }[];
  pages: number[];
  check_question?: string | null;
  can_simplify: boolean;
  honest_refusal?: boolean;
}

export interface GapFound {
  idea_id: string;
  label: string;
  reason?: string | null;
  prerequisite?: TopicCard | null;
  fixed: boolean;
}

export type Notice = { kind: "noise" | "nudge" | "caption_fix" | "unsure"; at: number; text?: string };

export interface LessonState {
  phase: "idle" | "starting" | "running" | "done" | "error";
  step: string | null;
  topic: TopicCard | null;
  confirmCard: TopicCard | null;
  cards: TopicCard[];
  sttDown: boolean;
  listen: { kind: string; max_s?: number | null } | null;
  storyTotal: number;
  story: StorySentence[];
  storyIsPrerequisite: boolean;
  ideas: IdeaState[];
  transcript: string;
  gapIdea: { idea_id: string; attempt: number; told?: boolean } | null;
  miniStory: { idea_id: string; text: string } | null;
  gaps: GapFound[];
  explain: Explain | null;
  thinking: boolean;
  notice: Notice | null;
  distress: { helpline: string; service: string } | null;
  paused: boolean;
  done: { stopped: string | null; saved: boolean; topic_id?: string | null } | null;
  finished: boolean;
  command: { action: string; args: Record<string, unknown>; needs_confirmation: boolean } | null;
  /** Book terms for the topic (lesson.term_cards), shown as chips while the student teaches. */
  terms: { en: string; ta?: string }[];
  error: string | null;
}

export const initialLesson: LessonState = {
  phase: "idle",
  step: null,
  topic: null,
  confirmCard: null,
  cards: [],
  sttDown: false,
  listen: null,
  storyTotal: 0,
  story: [],
  storyIsPrerequisite: false,
  ideas: [],
  transcript: "",
  gapIdea: null,
  miniStory: null,
  gaps: [],
  explain: null,
  thinking: false,
  notice: null,
  distress: null,
  paused: false,
  done: null,
  finished: false,
  command: null,
  terms: [],
  error: null,
};

export type LessonAction =
  | { type: "local.start"; topic?: TopicCard | null; ideas?: IdeaState[] }
  | { type: "local.reset" }
  | { type: "local.clearNotice" }
  | ({ type: string } & Record<string, unknown>);

const STATUSES: IdeaStatus[] = ["covered", "partly", "missing"];
const asStatus = (v: unknown): IdeaStatus => (STATUSES.includes(v as IdeaStatus) ? (v as IdeaStatus) : "missing");
const str = (v: unknown): string => (typeof v === "string" ? v : "");
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const arr = <T = unknown>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);
const card = (v: unknown): TopicCard | null => (v && typeof v === "object" ? (v as TopicCard) : null);

function setIdea(ideas: IdeaState[], id: string, patch: Partial<IdeaState>): IdeaState[] {
  if (!id) return ideas;
  const i = ideas.findIndex((x) => x.id === id);
  if (i === -1) return [...ideas, { id, status: "missing", ...patch }];
  const next = ideas.slice();
  next[i] = { ...next[i], ...patch };
  return next;
}

export const topicIdOf = (c: TopicCard | null | undefined) => c?.topic_id ?? c?.id ?? null;

export function lessonReducer(s: LessonState, a: LessonAction): LessonState {
  switch (a.type) {
    case "local.start":
      return { ...initialLesson, phase: "starting", topic: card(a.topic) ?? null, ideas: arr<IdeaState>(a.ideas) };
    case "local.reset":
      return initialLesson;
    case "local.clearNotice":
      return { ...s, notice: null };

    case "lesson.state": {
      const step = str(a.step) || s.step;
      return { ...s, phase: "running", step, thinking: step === "score" ? s.thinking : false, confirmCard: step === "topic" ? s.confirmCard : null, cards: step === "topic" ? s.cards : [] };
    }
    case "lesson.listen":
      return { ...s, phase: "running", listen: { kind: str(a.kind), max_s: num(a.max_s) }, thinking: false };
    case "lesson.topic_confirm":
      return { ...s, phase: "running", confirmCard: card(a.card), cards: [] };
    case "lesson.topic_cards":
      return { ...s, phase: "running", cards: arr<TopicCard>(a.cards).slice(0, 3), confirmCard: null };
    case "lesson.story_start":
      return { ...s, story: [], storyTotal: num(a.total) ?? 0, storyIsPrerequisite: false, confirmCard: null, cards: [], topic: s.topic };
    case "lesson.story": {
      const sentence: StorySentence = { index: num(a.index) ?? s.story.length, text: str(a.text), idea_ids: arr<string>(a.idea_ids) };
      const isPre = a.prerequisite != null && a.prerequisite !== false;
      const base = isPre && !s.storyIsPrerequisite ? [] : s.story.filter((x) => x.index !== sentence.index);
      return { ...s, story: [...base, sentence].sort((x, y) => x.index - y.index), storyTotal: num(a.total) ?? s.storyTotal, storyIsPrerequisite: isPre };
    }
    case "lesson.nudge":
      return { ...s, notice: { kind: "nudge", at: Date.now() } };
    case "lesson.noise":
      return { ...s, notice: { kind: "noise", at: Date.now() } };
    case "lesson.thinking":
      return { ...s, thinking: true };
    case "lesson.scores": {
      let ideas = s.ideas;
      for (const x of arr<Record<string, unknown>>(a.ideas)) {
        const id = str(x.idea_id);
        const status = asStatus(x.status);
        const prev = ideas.find((i) => i.id === id);
        ideas = setIdea(ideas, id, { status, evidence: str(x.evidence) || null, first_status: prev?.first_status ?? status });
      }
      return { ...s, ideas, transcript: str(a.transcript) || s.transcript, thinking: false };
    }
    case "lesson.live_scores": {
      // While the student teaches: ideas turn green as they go (never back to grey).
      let ideas = s.ideas;
      for (const x of arr<Record<string, unknown>>(a.ideas)) {
        const id = str(x.idea_id);
        const status = asStatus(x.status);
        const prev = ideas.find((i) => i.id === id);
        const rank = { missing: 0, partly: 1, covered: 2 } as const;
        if (!prev || rank[status] > rank[prev.status]) ideas = setIdea(ideas, id, { status, evidence: str(x.evidence) || prev?.evidence || null });
      }
      return { ...s, ideas };
    }
    case "lesson.term_cards":
      return { ...s, terms: arr<{ en?: unknown; ta?: unknown }>(a.terms).filter((t) => typeof t?.en === "string").slice(0, 8).map((t) => ({ en: String(t.en), ta: typeof t.ta === "string" ? t.ta : undefined })) };
    case "lesson.wrap_up":
      return { ...s, notice: { kind: "nudge", at: Date.now(), text: "wrap_up" } };
    case "lesson.caption_fix":
      return { ...s, transcript: str(a.transcript) || s.transcript, notice: { kind: "caption_fix", at: Date.now(), text: `${str(a.before)} → ${str(a.after)}` } };
    case "lesson.unsure_resolved": {
      let ideas = s.ideas;
      for (const id of arr<string>(a.covered)) ideas = setIdea(ideas, id, { status: "covered" });
      return { ...s, ideas, notice: { kind: "unsure", at: Date.now(), text: str(a.term) } };
    }
    case "lesson.gap_kind":
      return { ...s, gapIdea: { idea_id: str(a.idea_id), attempt: s.gapIdea && s.gapIdea.idea_id === a.idea_id ? s.gapIdea.attempt : 0, told: !!a.told }, miniStory: null, explain: null };
    case "lesson.gap_idea":
      return { ...s, gapIdea: { idea_id: str(a.idea_id), attempt: num(a.attempt) ?? 1, told: s.gapIdea && s.gapIdea.idea_id === a.idea_id ? s.gapIdea.told : undefined } };
    case "lesson.probe_score":
      return { ...s, ideas: setIdea(s.ideas, str(a.idea_id), { status: asStatus(a.status), evidence: str(a.evidence) || null }) };
    case "lesson.mini_story":
      return { ...s, miniStory: { idea_id: str(a.idea_id), text: str(a.text) } };
    case "lesson.idea_update":
      return { ...s, ideas: setIdea(s.ideas, str(a.idea_id), { status: asStatus(a.status) }) };
    case "lesson.explain":
      return {
        ...s,
        explain: {
          idea_id: (a.idea_id as string) ?? null,
          level: num(a.level),
          level_name: str(a.level_name) || null,
          sentences: arr<string>(a.sentences).filter((x) => typeof x === "string"),
          steps: arr<Explain["steps"][number]>(a.steps),
          pages: arr<number>(a.pages).filter((p) => typeof p === "number"),
          check_question: str(a.check_question) || null,
          can_simplify: a.can_simplify !== false,
          honest_refusal: !!a.honest_refusal,
        },
      };
    case "lesson.gap_found": {
      const g: GapFound = { idea_id: str(a.idea_id), label: str(a.label), reason: str(a.reason) || null, prerequisite: card(a.prerequisite), fixed: !!a.fixed };
      return { ...s, gaps: [...s.gaps.filter((x) => x.idea_id !== g.idea_id || x.label !== g.label), g] };
    }
    case "lesson.prerequisite":
      return { ...s, story: [], storyIsPrerequisite: true };
    case "lesson.gap_fixed":
      return { ...s, gaps: s.gaps.map((g) => (g.idea_id === a.idea_id ? { ...g, fixed: true } : g)) };
    case "lesson.idea_map": {
      const ideas: IdeaState[] = arr<Record<string, unknown>>(a.ideas).map((x) => ({
        id: str(x.idea_id),
        en: str(x.en) || undefined,
        ta: str(x.ta) || undefined,
        page: num(x.page),
        status: asStatus(x.status),
        first_status: x.first_status ? asStatus(x.first_status) : null,
        evidence: str(x.evidence) || null,
      }));
      const topic = card(a.topic) ?? s.topic;
      return { ...s, ideas: ideas.length ? ideas : s.ideas, topic: topic && num(a.page) ? { ...topic, page: num(a.page) ?? topic.page } : topic, finished: true, gapIdea: null };
    }
    case "lesson.distress":
      return { ...s, distress: { helpline: str(a.helpline) || "14416", service: str(a.service) || "Tele-MANAS" }, paused: true };
    case "lesson.paused":
      return { ...s, paused: true };
    case "lesson.resumed":
      return { ...s, paused: false, distress: null };
    case "lesson.stt_down":
      return { ...s, sttDown: true, cards: arr<TopicCard>(a.cards).slice(0, 3) };
    case "lesson.stt_up":
      return { ...s, sttDown: false };
    case "lesson.command":
      return { ...s, command: { action: str(a.action), args: (a.args as Record<string, unknown>) ?? {}, needs_confirmation: !!a.needs_confirmation } };
    case "lesson.done":
      return { ...s, phase: "done", listen: null, thinking: false, done: { stopped: (a.stopped as string) ?? null, saved: !!a.saved, topic_id: (a.topic_id as string) ?? null } };
    case "lesson.error":
      return { ...s, phase: "error", error: str(a.detail) || "The lesson stopped." };
    case "error":
      if (a.code === "lesson_running" || a.code === "no_lesson" || a.code === "lesson_unavailable") return { ...s, error: str(a.code) };
      if (a.code === "unknown_type" && String(a.detail ?? "").includes("lesson.")) return { ...s, error: "unknown_type" };
      return s;
    default:
      return s;
  }
}

/** Ideas as the IdeaMap component wants them. */
export const toLeaves = (ideas: IdeaState[]) => ideas.map((i) => ({ id: i.id, en: i.en || i.id, ta: i.ta, status: i.status, page: i.page ?? undefined }));
