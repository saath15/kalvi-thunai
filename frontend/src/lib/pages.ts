// Clients for the student pages: history (docs/api-history.md) and the proposed to-dos, study
// coach and notes routes (docs/api-pages.md). A route that does not exist yet answers 404/405,
// which the pages show as one calm retry line (never sample data).
import { ApiError, request, type Medium } from "./api";
import { titleIn } from "./text";
import type { AnswerCard } from "./card";

export interface HistoryTurn { id: number; role: "student" | "thunai" | string; text: string; ts: number }
export interface HistorySession {
  id: number;
  kind: "lesson" | "doubt" | "talk" | "revision" | string;
  topic_id?: string | null;
  title?: string | null;
  started_at: number;
  ended_at?: number | null;
  summary?: string | null;
  followups?: string[] | null;
  turns?: HistoryTurn[] | number | null;
}
export interface HistoryHit { session_id: number; turn_id: number | null; text: string; kind: string; started_at: number; summary?: string | null }

export interface Todo {
  id: number;
  kind: "homework" | "revision" | "exam" | "own" | string;
  title: string;
  topic_id?: string | null;
  due?: string | null;
  time?: string | null;
  done: boolean;
  source?: string;
  revisit_id?: number | null;
  /** "" or science, maths, social, english, tamil. */
  subject?: string;
  /** Revision items: `title` is the Tamil title when the book has one, `title_en` the English. */
  title_en?: string | null;
}

/** A to-do's title in the profile's medium (revision items carry both languages). */
export function todoTitle(t: Pick<Todo, "kind" | "title" | "title_en">, medium?: Medium | null, english = false): { text: string; tamil: boolean } {
  if (t.kind !== "revision" || !t.title_en) return { text: t.title, tamil: /[஀-௿]/.test(t.title) };
  const tt = titleIn({ title_en: t.title_en, title_ta: t.title }, medium, english);
  return { text: tt.main, tamil: tt.mainTamil };
}
export interface TodosResponse { today: string; items: Todo[]; checkins: { date: string; minutes: number; sessions: number; ideas_covered: number }[] }

export interface CoachItem { kind: string; topic_id: string; title_en?: string; title_ta?: string; idea_en?: string | null; page?: number | null; minutes?: number | null; reason?: string }
export interface CoachResponse {
  next_test: { title: string; due: string; days_left: number; topics?: string[] } | null;
  week: { date: string; items: CoachItem[] }[];
  this_week?: { minutes: number; sessions: number; ideas_covered: number; goal_minutes?: number | null } | null;
  note?: string | null;
}

export interface Note { id: number; title: string; card?: AnswerCard | null; text?: string | null; topic_id?: string | null; page?: number | null; source?: string; created_at: number }

export const pagesApi = {
  history: (limit = 20, offset = 0, kind = "") => request<{ sessions: HistorySession[] }>(`/api/history?limit=${limit}&offset=${offset}${kind ? `&kind=${encodeURIComponent(kind)}` : ""}`),
  historySearch: (q: string) => request<{ results: HistoryHit[] }>(`/api/history/search?q=${encodeURIComponent(q)}`),
  historySession: (id: number | string) => request<HistorySession>(`/api/history/${encodeURIComponent(String(id))}`),
  deleteSession: (id: number) => request<{ deleted: number }>(`/api/history/${id}`, { method: "DELETE", body: {} }),
  clearHistory: () => request<{ deleted: number }>("/api/history", { method: "DELETE", body: { confirm: true } }),
  familyHistory: (profileId: number | string) => request<{ sessions: HistorySession[] }>(`/api/family/history?profile_id=${encodeURIComponent(String(profileId))}&limit=20`),

  todos: (days = 7, from?: string) => request<TodosResponse>(`/api/todos?days=${days}${from ? `&from=${from}` : ""}`),
  addTodo: (t: { kind: string; title: string; due?: string | null; time?: string | null; topic_id?: string | null; subject?: string | null }) => request<Todo>("/api/todos", { method: "POST", body: t }),
  updateTodo: (id: number, patch: Partial<Todo>) => request<Todo>(`/api/todos/${id}`, { method: "PATCH", body: patch }),
  deleteTodo: (id: number) => request<{ deleted: number }>(`/api/todos/${id}`, { method: "DELETE", body: {} }),

  coach: () => request<CoachResponse>("/api/coach"),

  notes: (q = "", limit = 50) => request<{ notes: Note[] }>(`/api/notes?limit=${limit}${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  addNote: (n: { title: string; card?: AnswerCard | null; text?: string | null; topic_id?: string | null; page?: number | null; source: string }) => request<Note>("/api/notes", { method: "POST", body: n }),
  updateNote: (id: number, patch: { title?: string; text?: string }) => request<Note>(`/api/notes/${id}`, { method: "PATCH", body: patch }),
  deleteNote: (id: number) => request<{ deleted: number }>(`/api/notes/${id}`, { method: "DELETE", body: {} }),
};

/** The route did not answer on this server. */
export const isMissing = (err: unknown) => err instanceof ApiError && (err.kind === "not_ready" || (err.kind === "not_found" && !err.code));

export type Load<T> = { state: "loading" } | { state: "ok"; data: T } | { state: "missing" } | { state: "error"; message: string };

/** The last 7 days (oldest first) with minutes from day check-ins; days with no row are 0. */
export function lastSevenDays(checkins: { date: string; minutes: number }[], today = new Date()): { date: string; minutes: number }[] {
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const by = new Map(checkins.map((c) => [c.date, c.minutes]));
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 6 + i);
    return { date: iso(d), minutes: by.get(iso(d)) ?? 0 };
  });
}

export function dayLabel(unixSeconds: number, now = Date.now()): string {
  const d = new Date(unixSeconds * 1000);
  const today = new Date(now);
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(today) - start(d)) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: d.getFullYear() === today.getFullYear() ? undefined : "numeric" });
}

/** Groups sessions by day label, newest first, keeping order within a day. */
export function groupByDay<T extends { started_at: number }>(items: T[], now = Date.now()): { day: string; items: T[] }[] {
  const out: { day: string; items: T[] }[] = [];
  for (const it of items) {
    const day = dayLabel(it.started_at, now);
    const last = out[out.length - 1];
    if (last && last.day === day) last.items.push(it);
    else out.push({ day, items: [it] });
  }
  return out;
}

export const KIND_LABEL: Record<string, { en: string; ta: string }> = {
  lesson: { en: "Lesson", ta: "பாடம்" },
  doubt: { en: "Doubt", ta: "சந்தேகம்" },
  talk: { en: "Talk", ta: "பேச்சு" },
  revision: { en: "Revision", ta: "திருப்புதல்" },
};
