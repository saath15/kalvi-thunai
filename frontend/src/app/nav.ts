import { BarChart3, BookOpen, CalendarCheck2, History, House, MessageCircle, NotebookPen, PencilLine, RefreshCw, Settings, Sprout, Target, type LucideIcon } from "lucide-react";
import type { StringKey } from "@/i18n/en";

export interface Dest {
  id: string;
  path: string;
  /** i18n keys: the label, and what the student can say on this screen. */
  labelKey: StringKey;
  hintKey: StringKey;
  icon: LucideIcon;
}

const D = (id: string, icon: LucideIcon): Dest => ({ id, path: `/app/${id}`, labelKey: `nav.${id}` as StringKey, hintKey: `hint.${id}` as StringKey, icon });

export const HOME = D("home", House);
export const TALK = D("talk", MessageCircle);
export const LESSONS = D("lessons", BookOpen);
export const EXERCISES = D("exercises", PencilLine);
export const REVISE = D("revise", RefreshCw);
export const TODOS = D("todos", CalendarCheck2);
export const COACH = D("coach", Target);
export const HISTORY = D("history", History);
export const NOTES = D("notes", NotebookPen);
export const REPORTS = D("reports", BarChart3);
export const SETTINGS = D("settings", Settings);
export const HELP = D("help", Sprout);

/** Phone bottom bar (with the mic in the middle). */
export const MAIN_DESTS: Dest[] = [HOME, LESSONS, TODOS, HISTORY];
/** Full navigation (rail, drawer). */
export const ALL_DESTS: Dest[] = [HOME, TALK, LESSONS, EXERCISES, REVISE, TODOS, COACH, HISTORY, NOTES, REPORTS, SETTINGS, HELP];

export const destForPath = (pathname: string): Dest => ALL_DESTS.find((d) => pathname.startsWith(d.path)) ?? HOME;
