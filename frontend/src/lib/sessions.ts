// Sessions as chats (docs/api-sessions.md): list, one session with its turns, rename, pin,
// delete, resume and new; plus the helpers the screens use (day groups, open tabs).
import { request } from "./api";
import type { AnswerCard } from "./card";

export interface SessionItem {
  id: number;
  title: string;
  kind: string;
  subject?: string | null;
  units?: { unit_no: number; title?: string | null }[];
  pinned: boolean;
  started_at: number;
  last_activity?: number | null;
  ended_at?: number | null;
  live: boolean;
  turns: number;
  duration_s?: number | null;
  summary?: string | null;
  followups?: string[] | null;
}
export interface SessionTurn {
  id: number;
  role: "student" | "thunai" | string;
  text: string;
  ts: number;
  via?: "voice" | "typed" | string;
  card?: AnswerCard | null;
  book?: { topic_id?: string; unit_no?: number; page?: number }[];
  audio?: { url: string; mime: string; duration_ms?: number | null; expires_at?: number | null } | null;
}
export interface SessionFull extends Omit<SessionItem, "turns"> {
  turns: SessionTurn[];
  ideas_learned?: { topic_id: string; idea_id: string; idea_en?: string; idea_ta?: string; status: string }[];
}

const enc = encodeURIComponent;
export const sessionsApi = {
  list: (query = "", cursor = "") => request<{ pinned: SessionItem[]; sessions: SessionItem[]; next_cursor: string | null }>(`/api/sessions?limit=50${query ? `&query=${enc(query)}` : ""}${cursor ? `&cursor=${enc(cursor)}` : ""}`),
  get: (id: number | string) => request<SessionFull>(`/api/sessions/${enc(String(id))}`),
  turnsSince: (id: number | string, since: number) => request<{ turns: SessionTurn[]; live: boolean; title: string }>(`/api/sessions/${enc(String(id))}/turns?since=${since}`),
  patch: (id: number, body: { title?: string; pinned?: boolean }) => request<SessionItem>(`/api/sessions/${id}`, { method: "PATCH", body }),
  remove: (id: number) => request<{ deleted: number }>(`/api/sessions/${id}`, { method: "DELETE", body: {} }),
  resume: (id: number) => request<{ ok: boolean; session_id: number }>(`/api/sessions/${id}/resume`, { method: "POST", body: {} }),
  newSession: () => request<{ ok: boolean }>("/api/sessions/new", { method: "POST", body: {} }),
  audio: async (url: string): Promise<ArrayBuffer> => {
    const r = await fetch(url, { credentials: "same-origin" });
    if (!r.ok) throw new Error(`audio ${r.status}`);
    return r.arrayBuffer();
  },
};

export type DayGroup = "Today" | "Yesterday" | "This week" | "Older";

/** Today / Yesterday / This week (last 7 days) / Older, by local calendar day. Exported for tests. */
export function dayGroup(unixSeconds: number, now = Date.now()): DayGroup {
  const start = (t: number) => {
    const d = new Date(t);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  };
  const days = Math.round((start(now) - start(unixSeconds * 1000)) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return "This week";
  return "Older";
}

export function groupSessions(items: SessionItem[], now = Date.now()): { group: DayGroup; items: SessionItem[] }[] {
  const order: DayGroup[] = ["Today", "Yesterday", "This week", "Older"];
  const by = new Map<DayGroup, SessionItem[]>();
  for (const s of items) {
    const g = dayGroup(s.last_activity || s.started_at, now);
    by.set(g, [...(by.get(g) ?? []), s]);
  }
  return order.filter((g) => by.has(g)).map((group) => ({ group, items: by.get(group)! }));
}

export function duration(s?: number | null): string {
  if (!s || s < 1) return "";
  const m = Math.floor(s / 60);
  return m ? `${m} min` : `${Math.round(s)} s`;
}

/** Open session tabs (max 5, newest last); "live" is the current conversation. Exported for tests. */
export function openTab(tabs: string[], id: string, max = 5): string[] {
  if (tabs.includes(id)) return tabs;
  const next = [...tabs, id];
  while (next.length > max) {
    const drop = next.findIndex((t) => t !== "live");
    next.splice(drop, 1);
  }
  return next;
}
export const closeTab = (tabs: string[], id: string) => tabs.filter((t) => t !== id);
