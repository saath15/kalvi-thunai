// Home overview data: GET /api/reports/me and GET /api/progress/me (docs/api-reports.md), plus
// the pure functions that turn them into stats, chapter cards and badges. Real data only: with no
// study yet everything is zero and every badge is "not yet".
import { request, type Topic, type Medium, bookMedium } from "./api";

export interface ReportTopic { topic_id: string; title_en?: string; title_ta?: string; page?: number; known?: boolean }
export interface Report {
  period: string;
  minutes: number;
  sessions: number;
  topics_taught: ReportTopic[];
  ideas: { covered: number; partly: number; missing: number };
  gaps: { found: number; fixed: number };
  streak_days: number;
  due_revisits: (ReportTopic & { revisit_id?: number; interval_days?: number; due_at?: string })[];
  next_topics: (ReportTopic & { reason?: string })[];
}

export interface ProgressIdea { idea_id: string; idea_en?: string; idea_ta?: string | null; page?: number | null; score: number | null; last_status?: string | null; attempts: number; band?: string; label?: { en?: string; ta?: string } }
export interface ProgressTopic { topic_id: string; title_en?: string; title_ta?: string; chapter?: number | string; page?: number; strong: number; total: number; ideas: ProgressIdea[] }
export interface Progress { topics: ProgressTopic[] }

export const reportsApi = {
  me: (period: "week" | "month" | "all" = "all") => request<Report>(`/api/reports/me?period=${period}`),
  progress: () => request<Progress>("/api/progress/me"),
};

export type TopicStatus = "new" | "in_progress" | "done";

/** A topic is done when every key idea is strong, in progress once any idea was tried. */
export function topicStatus(p: ProgressTopic | undefined): TopicStatus {
  if (!p || !p.ideas.some((i) => i.attempts > 0)) return "new";
  return p.total > 0 && p.strong >= p.total ? "done" : "in_progress";
}

/** XP = ideas explained (covered at least once); a new level every 10. Starts at 0, level 1. */
export function xpOf(progress: Progress | null): { xp: number; level: number; toNext: number } {
  const xp = (progress?.topics ?? []).reduce((n, t) => n + t.ideas.filter((i) => i.last_status === "covered" || (i.score ?? 0) >= 0.7).length, 0);
  return { xp, level: Math.floor(xp / 10) + 1, toNext: 10 - (xp % 10) };
}

export interface ChapterCard {
  key: string;
  title: string;
  /** The book has this unit but no lesson pack yet. */
  noPack?: boolean;
  topics: (Topic & { status: TopicStatus })[];
  done: number;
  status: TopicStatus;
}

export function chapterCards(topics: Topic[], progress: Progress | null): ChapterCard[] {
  const byId = new Map((progress?.topics ?? []).map((t) => [t.topic_id, t]));
  const groups = new Map<string, ChapterCard>();
  for (const t of topics) {
    const key = String(t.chapter);
    const g = groups.get(key) ?? { key, title: t.chapter_title ? `${t.chapter}. ${t.chapter_title}` : `Chapter ${t.chapter}`, topics: [], done: 0, status: "new" as TopicStatus };
    const status = topicStatus(byId.get(t.id));
    g.topics.push({ ...t, status });
    groups.set(key, g);
  }
  return [...groups.values()].map((g) => {
    const done = g.topics.filter((t) => t.status === "done").length;
    const started = g.topics.some((t) => t.status !== "new");
    return { ...g, done, status: done === g.topics.length && done > 0 ? "done" : started ? "in_progress" : "new" };
  });
}

export interface BookUnit { unit_no: number; title: string; page?: number | null; has_pack: boolean }

/** GET /api/book/units?class=&medium=&subject= (every unit of the book, with or without a pack). */
export const bookApi = {
  units: (cls?: number, medium?: Medium, subject = "science") => {
    const q = new URLSearchParams({ subject });
    if (cls) q.set("class", String(cls));
    if (medium) q.set("medium", bookMedium(medium));
    return request<{ units: BookUnit[] }>(`/api/book/units?${q}`);
  },
};

/** Every unit of the book as a chapter card, in book order; units without a pack say so. */
export function withAllUnits(cards: ChapterCard[], units: BookUnit[] | null | undefined): ChapterCard[] {
  if (!units || !units.length) return cards;
  const byKey = new Map(cards.map((c) => [c.key, c]));
  const out: ChapterCard[] = units
    .slice()
    .sort((a, b) => a.unit_no - b.unit_no)
    .map((u) => {
      const c = byKey.get(String(u.unit_no));
      byKey.delete(String(u.unit_no));
      return c ?? { key: String(u.unit_no), title: `${u.unit_no}. ${u.title}`, topics: [], done: 0, status: "new" as TopicStatus, noPack: true };
    });
  return [...out, ...byKey.values()];
}

export interface Badge { id: string; label: string; labelTa: string; earned: boolean }

export function badges(report: Report | null, progress: Progress | null): Badge[] {
  const { xp } = xpOf(progress);
  return [
    { id: "first", label: "First lesson", labelTa: "முதல் பாடம்", earned: (report?.sessions ?? 0) > 0 || (report?.topics_taught.length ?? 0) > 0 },
    { id: "green", label: "First green leaf", labelTa: "முதல் பச்சை இலை", earned: xp >= 1 },
    { id: "streak3", label: "3-day streak", labelTa: "3 நாள் தொடர்", earned: (report?.streak_days ?? 0) >= 3 },
    { id: "gap", label: "Fixed a basic", labelTa: "அடிப்படை சரி", earned: (report?.gaps.fixed ?? 0) > 0 },
    { id: "ten", label: "10 ideas", labelTa: "10 கருத்துகள்", earned: xp >= 10 },
  ];
}

export const MAX_TOPIC_CARDS = 12;
export { bookMedium, type Medium };
