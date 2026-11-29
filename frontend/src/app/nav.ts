import { BarChart3, BookOpen, CalendarCheck2, GraduationCap, History, House, MessageCircle, NotebookPen, PencilLine, RefreshCw, Settings, Sprout, Target, type LucideIcon } from "lucide-react";

export interface Dest {
  id: string;
  path: string;
  label: string;
  labelTa: string;
  icon: LucideIcon;
  /** What the student can say on this screen. */
  hint: string;
}

const D = (id: string, label: string, labelTa: string, icon: LucideIcon, hint: string): Dest => ({ id, path: `/app/${id}`, label, labelTa, icon, hint });

export const HOME = D("home", "Home", "முகப்பு", House, "Sollu: “Inniku enna padikkalam?”");
export const TALK = D("talk", "Talk", "பேசு", MessageCircle, "Sollu: “Photosynthesis puriyala”");
export const LESSONS = D("lessons", "Lessons", "பாடங்கள்", BookOpen, "Sollu: “NASA paadam start pannu”");
export const EXERCISES = D("exercises", "Exercises", "பயிற்சிகள்", PencilLine, "Sollu: “Unit 2, exercise 3”");
export const REVISE = D("revise", "Revise", "திருப்பு", RefreshCw, "Sollu: “Quiz me”");
export const TODOS = D("todos", "To-dos", "செய்ய வேண்டியவை", CalendarCheck2, "Sollu: “Naalaikku test irukku”");
export const COACH = D("coach", "Study Coach", "படிப்பு திட்டம்", Target, "Sollu: “Indha vaaram enna padikkanum?”");
export const HISTORY = D("history", "History", "வரலாறு", History, "Sollu: “Naan nethu enna padichen?”");
export const NOTES = D("notes", "Notes", "குறிப்புகள்", NotebookPen, "Sollu: “Notes kaattu”");
export const REPORTS = D("reports", "Reports", "அறிக்கை", BarChart3, "Sollu: “Report kaattu”");
export const SETTINGS = D("settings", "Settings", "அமைப்புகள்", Settings, "Sollu: “Settings thira”");
export const HELP = D("help", "What can Thunai do", "என்ன செய்ய முடியும்", Sprout, "Sollu: “Help”");

/** Phone bottom bar (with the mic in the middle). */
export const MAIN_DESTS: Dest[] = [HOME, LESSONS, TODOS, HISTORY];
/** Full navigation (rail, drawer). */
export const ALL_DESTS: Dest[] = [HOME, TALK, LESSONS, EXERCISES, REVISE, TODOS, COACH, HISTORY, NOTES, REPORTS, SETTINGS, HELP];

const LESSON_DEST: Dest = { id: "lesson", path: "/app/lesson", label: "Lesson", labelTa: "பாடம்", icon: GraduationCap, hint: "Sollu: “Innoru thadava sollu”" };

export const destForPath = (pathname: string): Dest =>
  pathname.startsWith("/app/lesson") && !pathname.startsWith("/app/lessons") ? LESSON_DEST : (ALL_DESTS.find((d) => pathname.startsWith(d.path)) ?? HOME);
