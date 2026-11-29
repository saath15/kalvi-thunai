// GET /api/progress/subjects (docs/api-home.md): recent units per subject. Home's subject cards
// and its Continue card both read this one source, so they always agree on what was last opened.
import { request } from "./api";

export interface SubjectUnit { unit_no: number; title: string; page?: number | null; topic_id?: string | null; progress?: number | null; last_opened?: number | null }
export interface SubjectProgress { subject: string; available: boolean; class?: number; units_total: number; units_touched?: number; recent: SubjectUnit[]; start_here: SubjectUnit[] }

export const subjectsApi = { list: () => request<{ subjects: SubjectProgress[] }>("/api/progress/subjects") };

/** The most recently opened unit across every subject (each subject's recent[0], latest last_opened). */
export function latestRecent(subjects: SubjectProgress[] | null | undefined): { subject: string; unit: SubjectUnit } | null {
  let best: { subject: string; unit: SubjectUnit } | null = null;
  for (const s of subjects ?? []) {
    const u = s.recent?.[0];
    if (!u) continue;
    if (!best || (u.last_opened ?? 0) > (best.unit.last_opened ?? 0)) best = { subject: s.subject, unit: u };
  }
  return best;
}

/** Where a new student starts: the first "start here" unit of the first subject that has one. */
export function firstStart(subjects: SubjectProgress[] | null | undefined): { subject: string; unit: SubjectUnit } | null {
  for (const s of subjects ?? []) if (s.start_here?.[0]) return { subject: s.subject, unit: s.start_here[0] };
  return null;
}
