// Small wording helpers shared by Home, Lessons, Progress and the charts: proper plurals and the
// title in the profile's book medium (English medium reads title_en first, Tamil medium title_ta).
import type { Medium } from "./api";

/** "1 idea", "2 ideas", "0 ideas". */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}
export const ideasN = (n: number) => plural(n, "idea");

export interface Titled { title_en?: string | null; title_ta?: string | null }
export interface MediumTitle { main: string; mainTamil: boolean; sub: string | null; subTamil: boolean }

/**
 * The title in the book's medium, with the other language as an optional subtitle. `english`
 * (an English display language) puts the English title first whatever the medium; the Tamil one is
 * then only a subtitle, which callers wrap in a data-bilingual-term element.
 */
export function titleIn(t: Titled, medium?: Medium | null, english = false): MediumTitle {
  const en = (t.title_en ?? "").trim();
  const ta = (t.title_ta ?? "").trim();
  const tamil = medium === "tamil" && !english;
  const first = tamil ? ta || en : en || ta;
  const mainTamil = first !== "" && first === ta && first !== en;
  const other = mainTamil ? en : ta;
  const sub = other && other !== first ? other : null;
  return { main: first, mainTamil, sub, subTamil: !!sub && !mainTamil };
}

/** Level from ideas explained (strong in mastery): a new level every 10, starting at level 1. */
export function levelOf(explained: number): { level: number; toNext: number } {
  const x = Math.max(0, Math.floor(explained || 0));
  return { level: Math.floor(x / 10) + 1, toNext: 10 - (x % 10) };
}
