// Home charts data (GET /api/progress/charts, docs/api-home.md) and the one plain sentence under
// each chart, in the student's talk language. Sentences come only from the returned numbers.
import { request } from "./api";
import { ideasN, plural } from "./text";

export interface WeekDay { date: string; day: string; minutes: number; is_today: boolean }
export interface SubjectIdeas { subject: string; explained: number; total: number; available: boolean }
export interface Mastery { strong: number; getting_there: number; needs_practice: number }
export type Bucket = keyof Mastery;
export interface BucketTopic { topic_id: string; title: string }
export interface WeekGrowth { week_start: string; explained: number }
export interface Charts {
  today: string;
  streak: number;
  week: WeekDay[];
  week_minutes_total: number;
  last_week_minutes: number;
  subjects: SubjectIdeas[];
  mastery: Mastery;
  buckets: Record<Bucket, BucketTopic[]>;
  weekly: WeekGrowth[];
}

export const chartsApi = { get: () => request<Charts>("/api/progress/charts") };

/** Sentence language = the display language: Tamil, Tanglish (also when unset), else English
 *  (English and the talk-only languages Hindi, Telugu, Malayalam, Kannada). */
export type Lang = "tanglish" | "tamil" | "english";
export const langOf = (l?: string | null): Lang => (l === "tamil" ? "tamil" : !l || l === "tanglish" ? "tanglish" : "english");

/** One colour per subject, shared by the subject cards and the charts. */
export const SUBJECT_COLOR: Record<string, string> = {
  science: "#2e7d32",
  maths: "#1f6f8b",
  social: "#a85d00",
  english: "#6a4fb3",
  tamil: "#b0306a",
};
export const subjectColor = (s: string) => SUBJECT_COLOR[s] ?? "#2e7d32";

const SUBJECT_NAME: Record<string, { en: string; ta: string }> = {
  science: { en: "Science", ta: "அறிவியல்" },
  maths: { en: "Maths", ta: "கணிதம்" },
  social: { en: "Social Science", ta: "சமூக அறிவியல்" },
  english: { en: "English", ta: "ஆங்கிலம்" },
  tamil: { en: "Tamil", ta: "தமிழ்" },
};
export const subjectName = (s: string, lang: Lang = "english") => (lang === "tamil" ? SUBJECT_NAME[s]?.ta : SUBJECT_NAME[s]?.en) ?? s;

export const BUCKETS: { id: Bucket; en: string; tanglish: string; ta: string; color: string }[] = [
  { id: "strong", en: "Strong", tanglish: "Strong", ta: "நல்லா தெரியும்", color: "#2e7d32" },
  { id: "getting_there", en: "Getting there", tanglish: "Getting there", ta: "வந்துட்டு இருக்கு", color: "#b86e00" },
  { id: "needs_practice", en: "Need practice", tanglish: "Need practice", ta: "பயிற்சி வேணும்", color: "#c0392b" },
];
export const bucketLabel = (b: Bucket, lang: Lang) => {
  const x = BUCKETS.find((y) => y.id === b)!;
  return lang === "tamil" ? x.ta : lang === "tanglish" ? x.tanglish : x.en;
};

const n = (v: unknown) => (typeof v === "number" && Number.isFinite(v) && v > 0 ? Math.round(v) : 0);

export const weekIsEmpty = (c: Pick<Charts, "week">) => !c.week?.some((d) => n(d.minutes) > 0);

/** "Indha vaaram 25 nimisham padicha, pona vaaratha vida 10 adhigam!" from the week's minutes. */
export function weekSentence(c: Pick<Charts, "week" | "week_minutes_total" | "last_week_minutes">, lang: Lang): string {
  const t = n(c.week_minutes_total) || (c.week ?? []).reduce((s, d) => s + n(d.minutes), 0);
  const l = n(c.last_week_minutes);
  const T = {
    tanglish: {
      none: "Innum padikkala, first topic start pannalaama?",
      noneLast: `Indha vaaram innum padikkala. Pona vaaram ${l} nimisham, inniki start pannalaama?`,
      first: `Indha vaaram ${t} nimisham padicha, super start!`,
      more: `Indha vaaram ${t} nimisham padicha, pona vaaratha vida ${t - l} adhigam!`,
      same: `Indha vaaram ${t} nimisham padicha, pona vaaram maadhiriye!`,
      less: `Indha vaaram ${t} nimisham padicha. Pona vaaram ${l}, konjam konjama yethalaam!`,
    },
    tamil: {
      none: "இன்னும் படிக்கலை, முதல் தலைப்பைத் தொடங்கலாமா?",
      noneLast: `இந்த வாரம் இன்னும் படிக்கலை. போன வாரம் ${l} நிமிடம், இன்னைக்கு தொடங்கலாமா?`,
      first: `இந்த வாரம் ${t} நிமிடம் படிச்சே, சூப்பர் தொடக்கம்!`,
      more: `இந்த வாரம் ${t} நிமிடம் படிச்சே, போன வாரத்தை விட ${t - l} அதிகம்!`,
      same: `இந்த வாரம் ${t} நிமிடம் படிச்சே, போன வாரம் மாதிரியே!`,
      less: `இந்த வாரம் ${t} நிமிடம் படிச்சே. போன வாரம் ${l}, கொஞ்சம் கொஞ்சமா ஏத்தலாம்!`,
    },
    english: {
      none: "No study yet. Shall we start with a topic?",
      noneLast: `No study yet this week. Last week you did ${plural(l, "minute")}. Start today?`,
      first: `You studied ${plural(t, "minute")} this week. Great start!`,
      more: `You studied ${plural(t, "minute")} this week, ${t - l} more than last week!`,
      same: `You studied ${plural(t, "minute")} this week, the same as last week!`,
      less: `You studied ${plural(t, "minute")} this week. Last week was ${l}, let's build it back up!`,
    },
  }[lang];
  if (!t) return l ? T.noneLast : T.none;
  if (!l) return T.first;
  return t > l ? T.more : t === l ? T.same : T.less;
}

/** Subjects that have a book with ideas to learn (the ones a bar makes sense for). */
export const ideaRows = (subjects: SubjectIdeas[] | undefined) => (subjects ?? []).filter((s) => s.available && n(s.total) > 0);
export const ideasIsEmpty = (subjects: SubjectIdeas[] | undefined) => !ideaRows(subjects).some((s) => n(s.explained) > 0);

/** "Science-la 80-la 12 ideas explain panna!" from explained / total per subject. */
export function ideasSentence(subjects: SubjectIdeas[] | undefined, lang: Lang): string {
  const rows = ideaRows(subjects).filter((s) => n(s.explained) > 0);
  if (!rows.length)
    return {
      tanglish: "Innum ideas explain pannala. Talk-la enakku solli kudu, inga varum!",
      tamil: "இன்னும் எந்த கருத்தும் விளக்கலை. பேசும்போது எனக்குச் சொல்லிக் கொடு, இங்கே வரும்!",
      english: "No ideas explained yet. Teach me a topic in Talk and it shows here!",
    }[lang];
  const parts = rows.map((s) => {
    const e = Math.min(n(s.explained), n(s.total));
    if (lang === "tamil") return `${subjectName(s.subject, "tamil")}ல ${n(s.total)}-ல ${e}`;
    if (lang === "tanglish") return `${subjectName(s.subject)}-la ${n(s.total)}-la ${ideasN(e)}`;
    return `${e} of ${plural(n(s.total), "idea")} in ${subjectName(s.subject)}`;
  });
  const list = parts.join(", ");
  return { tanglish: `${list} explain panna mudiyum!`, tamil: `${list} கருத்து விளக்க முடியும்!`, english: `You can explain ${list}!` }[lang];
}

export const masteryTotal = (m: Mastery | undefined) => (m ? n(m.strong) + n(m.getting_there) + n(m.needs_practice) : 0);

/** The bucket a "Revise" ask should open: the weakest one that has ideas (none when all are strong). */
export function reviseBucket(m: Mastery | undefined): Bucket | null {
  if (n(m?.needs_practice) > 0) return "needs_practice";
  if (n(m?.getting_there) > 0) return "getting_there";
  return null;
}

/**
 * "1 idea getting there, 2 need practice." plus the ask "Revise pannalaama?" (the ask is empty
 * when every idea is strong, then a cheer instead). Only the first part names the noun.
 */
export function masteryParts(m: Mastery | undefined, lang: Lang): { text: string; ask: string } {
  if (!masteryTotal(m))
    return {
      text: {
        tanglish: "Innum edhuvum try pannala. Oru topic solli kudutha inga theriyum!",
        tamil: "இன்னும் எதுவும் முயற்சி செய்யலை. ஒரு தலைப்பைச் சொல்லிக் கொடுத்தா இங்கே தெரியும்!",
        english: "Nothing tried yet. Teach me a topic and it shows here!",
      }[lang],
      ask: "",
    };
  const rows = BUCKETS.map((b) => ({ id: b.id, v: n(m![b.id]) })).filter((b) => b.v > 0);
  const parts = rows.map(({ id, v }, i) => {
    if (lang === "tamil") return `${v}${i === 0 ? " கருத்து" : ""} ${bucketLabel(id, "tamil")}`;
    const count = i === 0 ? ideasN(v) : String(v);
    const word = id === "strong" ? "strong" : id === "getting_there" ? "getting there" : v === 1 ? "needs practice" : "need practice";
    return `${count} ${word}`;
  });
  const text = `${parts.join(", ")}.`;
  const ask = reviseBucket(m)
    ? { tanglish: "Revise pannalaama?", tamil: "திருப்பிப் பார்க்கலாமா?", english: "Shall we revise them?" }[lang]
    : "";
  const cheer = { tanglish: "Semma!", tamil: "சூப்பர்!", english: "Brilliant!" }[lang];
  return { text: ask ? text : `${text} ${cheer}`, ask };
}

/** The whole mastery sentence (also the chart's aria-label). */
export function masterySentence(m: Mastery | undefined, lang: Lang): string {
  const { text, ask } = masteryParts(m, lang);
  return ask ? `${text} ${ask}` : text;
}

export const growthIsEmpty = (w: WeekGrowth[] | undefined) => !(w ?? []).some((x) => n(x.explained) > 0);

/** This week against last week, from the six weekly counts (oldest first). */
export function growthSentence(w: WeekGrowth[] | undefined, lang: Lang): string {
  const list = w ?? [];
  if (growthIsEmpty(list))
    return {
      tanglish: "Innum ideas explain pannala. Indha vaaram first idea explain pannalaama?",
      tamil: "இன்னும் கருத்து எதுவும் விளக்கலை. இந்த வாரம் முதல் கருத்தை விளக்கலாமா?",
      english: "No ideas explained yet. Shall we explain the first one this week?",
    }[lang];
  const a = n(list[list.length - 1]?.explained);
  const b = n(list[list.length - 2]?.explained);
  const best = Math.max(...list.map((x) => n(x.explained)));
  const T = {
    tanglish: {
      zero: `Indha vaaram innum illa. Oru vaarathula ${best} varaikum panniruka, thirumba pannalaam!`,
      more: `Indha vaaram ${ideasN(a)} explain panna, pona vaaratha vida ${a - b} adhigam!`,
      same: `Indha vaaram ${ideasN(a)} explain panna, pona vaaram maadhiriye!`,
      less: `Indha vaaram ${ideasN(a)} explain panna. Pona vaaram ${b}, innum konjam pannalaam!`,
    },
    tamil: {
      zero: `இந்த வாரம் இன்னும் இல்லை. ஒரு வாரத்துல ${best} வரை செஞ்சிருக்கே, மறுபடி செய்யலாம்!`,
      more: `இந்த வாரம் ${a} கருத்து விளக்கினே, போன வாரத்தை விட ${a - b} அதிகம்!`,
      same: `இந்த வாரம் ${a} கருத்து விளக்கினே, போன வாரம் மாதிரியே!`,
      less: `இந்த வாரம் ${a} கருத்து விளக்கினே. போன வாரம் ${b}, இன்னும் கொஞ்சம் செய்யலாம்!`,
    },
    english: {
      zero: `None yet this week. Your best week had ${best}, you can do it again!`,
      more: `You explained ${ideasN(a)} this week, ${a - b} more than last week!`,
      same: `You explained ${ideasN(a)} this week, the same as last week!`,
      less: `You explained ${ideasN(a)} this week. Last week was ${b}, a little more and you're there!`,
    },
  }[lang];
  if (!a) return T.zero;
  return a > b ? T.more : a === b ? T.same : T.less;
}

/** "Nov 3" style label for a week start (local, no time zone shift). */
export function weekLabel(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}
