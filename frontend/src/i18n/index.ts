// UI language: one string table per display language (en, ta, tanglish in Latin letters), a
// t(key, vars) helper, and useT() that follows the signed-in student's talk_language. Before
// sign-in the choice comes from the EN | தமிழ் | Tanglish switch (localStorage, default Tanglish).
// Hindi, Telugu, Malayalam and Kannada tables are generated from English (scripts/gen_i18n.py).
import { useSyncExternalStore } from "react";
import { useOptionalSession } from "@/state/session";
import { en, type StringKey } from "./en";
import { ta } from "./ta";
import { tanglish } from "./tanglish";
import { hi } from "./hi";
import { te } from "./te";
import { ml } from "./ml";
import { kn } from "./kn";

export type Display = "en" | "ta" | "tanglish" | "hi" | "te" | "ml" | "kn";
export type { StringKey };
export const TABLES: Record<Display, Record<StringKey, string>> = { en, ta, tanglish, hi, te, ml, kn };

const OF_TALK: Record<string, Display> = { tamil: "ta", tanglish: "tanglish", english: "en", hindi: "hi", telugu: "te", malayalam: "ml", kannada: "kn" };
/** Display language for a talk language: the whole app follows the language it talks in. */
export function displayOf(talk?: string | null): Display {
  if (!talk) return "tanglish";
  return OF_TALK[talk] ?? "en";
}
/** The talk language a display choice stands for (carried into sign-up). */
export const talkOf = (d: Display) => (Object.keys(OF_TALK).find((k) => OF_TALK[k] === d) ?? "english") as "tamil" | "tanglish" | "english" | "hindi" | "telugu" | "malayalam" | "kannada";
/** Screens that show book titles in English and never Tamil script: every language but Tamil and Tanglish. */
export const hidesTamil = (d: Display) => d !== "ta" && d !== "tanglish";
/** The `lang` of text in a display language (Tanglish is written in Latin letters). */
export const langOf = (d: Display) => (d === "tanglish" ? "en" : d);

const KEY = "kt_display";
const listeners = new Set<() => void>();
function readStored(): Display {
  try {
    const v = localStorage.getItem(KEY);
    return v === "en" || v === "ta" || v === "tanglish" ? v : "tanglish";
  } catch {
    return "tanglish";
  }
}
let stored: Display = typeof window === "undefined" ? "tanglish" : readStored();
/** The language someone picked with the switch on this device, or null when nobody touched it. */
export function getChosenDisplay(): Display | null {
  try {
    const v = localStorage.getItem(KEY);
    return v === "en" || v === "ta" || v === "tanglish" ? v : null;
  } catch {
    return null;
  }
}
export function getStoredDisplay(): Display {
  return stored;
}
export function setStoredDisplay(d: Display) {
  stored = d;
  try {
    localStorage.setItem(KEY, d);
  } catch {
    /* private window: keep it for this visit */
  }
  listeners.forEach((l) => l());
}
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};

/** Fill {name} placeholders. */
export function format(s: string, vars?: Record<string, string | number>): string {
  return vars ? s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : s;
}
export function translate(d: Display, key: StringKey, vars?: Record<string, string | number>): string {
  return format(TABLES[d][key] ?? en[key], vars);
}

/** A pair of server texts in the display language: English for en and Tanglish, Tamil for ta. */
export function pickText(d: Display, enText?: string | null, taText?: string | null): string {
  const e = (enText ?? "").trim(), t = (taText ?? "").trim();
  if (d === "ta") return t || e;
  return e || t;
}

/** The display language last rendered, for code outside components (error lines, toasts). */
let current: Display = stored;
export const getCurrentDisplay = (): Display => current;

export function useDisplay(): Display {
  const me = useOptionalSession()?.me;
  const pre = useSyncExternalStore(subscribe, getStoredDisplay, getStoredDisplay);
  current = me ? displayOf(me.talk_language) : pre;
  return current;
}

/** The student's own name for the study friend in place of "Thunai" (the app keeps its name). */
export function named(text: string, name?: string | null): string {
  if (!name || name === "Thunai") return text;
  return text.replace(/(?<!Kalvi )Thunai/g, name).replace(/(?<!கல்வித் )துணை(?![ா-்])/g, name);
}

export function useT() {
  const d = useDisplay();
  const name = useOptionalSession()?.me?.assistant_name;
  return {
    d,
    t: (key: StringKey, vars?: Record<string, string | number>) => format(named(translate(d, key), name), vars),
    pick: (enText?: string | null, taText?: string | null) => pickText(d, enText, taText),
    /** `lang` attribute for text in the display language. */
    lang: langOf(d),
    /** Tamil-script class (font) for text in the display language. */
    taClass: d === "ta" ? "ta" : "",
  };
}

/** Tamil script anywhere in a string (used by tests and by the medium fallbacks). */
export const TAMIL_SCRIPT = /[஀-௿]/;
