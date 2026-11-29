import { describe, expect, it } from "vitest";
import { ideasN, levelOf, plural, titleIn } from "../src/lib/text";
import { todoTitle } from "../src/lib/pages";

describe("to-do title in the book's medium", () => {
  const rev = { kind: "revision", title: "அலகு முன்னொட்டுகள்", title_en: "Unit Prefixes" };
  it("revision items follow the medium", () => {
    expect(todoTitle(rev, "english")).toEqual({ text: "Unit Prefixes", tamil: false });
    expect(todoTitle(rev, "tamil")).toEqual({ text: "அலகு முன்னொட்டுகள்", tamil: true });
  });
  it("the student's own to-dos stay as typed", () => {
    expect(todoTitle({ kind: "own", title: "Maths homework" }, "tamil")).toEqual({ text: "Maths homework", tamil: false });
  });
});

describe("plurals", () => {
  it("uses the singular only for exactly one", () => {
    expect(ideasN(0)).toBe("0 ideas");
    expect(ideasN(1)).toBe("1 idea");
    expect(ideasN(2)).toBe("2 ideas");
    expect(plural(1, "session")).toBe("1 session");
    expect(plural(3, "day")).toBe("3 days");
    expect(plural(2, "child", "children")).toBe("2 children");
  });
});

describe("level", () => {
  it("starts at level 1 and goes up every 10 ideas", () => {
    expect(levelOf(0)).toEqual({ level: 1, toNext: 10 });
    expect(levelOf(1)).toEqual({ level: 1, toNext: 9 });
    expect(levelOf(10)).toEqual({ level: 2, toNext: 10 });
    expect(levelOf(NaN)).toEqual({ level: 1, toNext: 10 });
  });
});

describe("title in the book's medium", () => {
  const t = { title_en: "Fundamental Quantities", title_ta: "அடிப்படை அளவைகள்" };
  it("English medium reads the English title, Tamil as the subtitle", () => {
    expect(titleIn(t, "english")).toEqual({ main: "Fundamental Quantities", mainTamil: false, sub: "அடிப்படை அளவைகள்", subTamil: true });
  });
  it("Tamil medium reads the Tamil title, English as the subtitle", () => {
    expect(titleIn(t, "tamil")).toEqual({ main: "அடிப்படை அளவைகள்", mainTamil: true, sub: "Fundamental Quantities", subTamil: false });
  });
  it("defaults to English when the medium is unknown", () => {
    expect(titleIn(t, undefined).main).toBe("Fundamental Quantities");
  });
  it("falls back to the only title there is, without a subtitle", () => {
    expect(titleIn({ title_ta: "அலகு" }, "english")).toEqual({ main: "அலகு", mainTamil: true, sub: null, subTamil: false });
    expect(titleIn({ title_en: "Units", title_ta: "" }, "tamil")).toEqual({ main: "Units", mainTamil: false, sub: null, subTamil: false });
    expect(titleIn({ title_en: "Same", title_ta: "Same" }, "tamil").sub).toBeNull();
  });
});
