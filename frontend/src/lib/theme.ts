// Light, dark or the device's own choice. A signed-in student's choice is saved on their profile;
// before sign-in (and as the first paint next time) it is kept in this browser.
import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark" | "system";
export const THEMES: Theme[] = ["light", "dark", "system"];
const KEY = "kt_theme";
const listeners = new Set<() => void>();

export const isTheme = (v: unknown): v is Theme => v === "light" || v === "dark" || v === "system";

export function storedTheme(): Theme {
  try {
    const v = localStorage.getItem(KEY);
    return isTheme(v) ? v : "system";
  } catch {
    return "system";
  }
}

const deviceDark = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-color-scheme: dark)").matches;
export const isDark = (t: Theme) => t === "dark" || (t === "system" && deviceDark());

let current: Theme = typeof window === "undefined" ? "system" : storedTheme();

function paint() {
  document.documentElement.classList.toggle("dark", isDark(current));
}

export function setTheme(t: Theme) {
  current = t;
  try {
    localStorage.setItem(KEY, t);
  } catch {
    /* private window: keep it for this visit */
  }
  paint();
  listeners.forEach((l) => l());
}

/** Paint the stored theme and follow the device while the choice is "system". Call once at start. */
export function startTheme() {
  paint();
  window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", paint);
}

export function useTheme(): Theme {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => current,
    () => current,
  );
}
