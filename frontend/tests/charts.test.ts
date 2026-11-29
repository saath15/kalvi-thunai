import { describe, expect, it } from "vitest";
import {
  growthIsEmpty, growthSentence, ideaRows, ideasIsEmpty, ideasSentence, langOf, masteryParts, masterySentence, masteryTotal, reviseBucket, weekIsEmpty, weekSentence,
  type Charts, type SubjectIdeas,
} from "../src/lib/charts";

const days = (mins: number[]) => mins.map((m, i) => ({ date: `2026-11-${23 + i}`, day: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i], minutes: m, is_today: i === 6 }));
const week = (mins: number[], last: number) => ({ week: days(mins), week_minutes_total: mins.reduce((a, b) => a + b, 0), last_week_minutes: last });

// A brand-new student: what /api/progress/charts returns with no rows (docs/api-home.md).
const EMPTY: Charts = {
  today: "2026-11-29", streak: 0, week: days([0, 0, 0, 0, 0, 0, 0]), week_minutes_total: 0, last_week_minutes: 0,
  subjects: [{ subject: "science", explained: 0, total: 420, available: true }, { subject: "maths", explained: 0, total: 0, available: false }],
  mastery: { strong: 0, getting_there: 0, needs_practice: 0 },
  buckets: { strong: [], getting_there: [], needs_practice: [] },
  weekly: Array.from({ length: 6 }, (_, i) => ({ week_start: `2026-10-${19 + i}`, explained: 0 })),
};

describe("talk language", () => {
  it("defaults to Tanglish", () => {
    expect(langOf(undefined)).toBe("tanglish");
    expect(langOf("tamil")).toBe("tamil");
    expect(langOf("english")).toBe("english");
    expect(langOf("hindi")).toBe("english"); // talk-only languages show English sentences
  });
});

describe("empty data", () => {
  it("every chart is empty for a new student, with a friendly sentence", () => {
    expect(weekIsEmpty(EMPTY)).toBe(true);
    expect(ideasIsEmpty(EMPTY.subjects)).toBe(true);
    expect(masteryTotal(EMPTY.mastery)).toBe(0);
    expect(growthIsEmpty(EMPTY.weekly)).toBe(true);
    expect(weekSentence(EMPTY, "tanglish")).toBe("Innum padikkala, first topic start pannalaama?");
    expect(ideasSentence(EMPTY.subjects, "english")).toMatch(/No ideas explained yet/);
    expect(masterySentence(EMPTY.mastery, "english")).toMatch(/Nothing tried yet/);
    expect(growthSentence(EMPTY.weekly, "tanglish")).toMatch(/^Innum/);
  });
  it("copes with missing or odd fields", () => {
    expect(weekIsEmpty({ week: [] })).toBe(true);
    expect(weekSentence({ week: [], week_minutes_total: 0, last_week_minutes: 0 }, "english")).toMatch(/No study yet/);
    expect(ideasSentence(undefined, "tamil")).toMatch(/இன்னும்/);
    expect(masterySentence(undefined, "tanglish")).toMatch(/^Innum/);
    expect(growthSentence(undefined, "english")).toMatch(/No ideas/);
    expect(weekSentence({ week: days([-5, NaN as unknown as number, 0, 0, 0, 0, 0]), week_minutes_total: -5, last_week_minutes: NaN }, "english")).toMatch(/No study yet/);
  });
  it("leaves subjects without a book out of the ideas bars", () => {
    expect(ideaRows(EMPTY.subjects).map((s) => s.subject)).toEqual(["science"]);
  });
});

describe("week sentence", () => {
  it("compares with last week from the numbers only", () => {
    expect(weekSentence(week([5, 0, 10, 0, 0, 0, 10], 15), "tanglish")).toBe("Indha vaaram 25 nimisham padicha, pona vaaratha vida 10 adhigam!");
    expect(weekSentence(week([5, 0, 10, 0, 0, 0, 10], 15), "english")).toBe("You studied 25 minutes this week, 10 more than last week!");
    expect(weekSentence(week([10, 0, 0, 0, 0, 0, 0], 10), "english")).toMatch(/same as last week/);
    expect(weekSentence(week([4, 0, 0, 0, 0, 0, 0], 10), "english")).toBe("You studied 4 minutes this week. Last week was 10, let's build it back up!");
    expect(weekSentence(week([4, 0, 0, 0, 0, 0, 0], 0), "tamil")).toContain("4 நிமிடம்");
    expect(weekSentence(week([0, 0, 0, 0, 0, 0, 0], 12), "tanglish")).toContain("Pona vaaram 12 nimisham");
  });
});

describe("ideas sentence", () => {
  const subjects: SubjectIdeas[] = [{ subject: "science", explained: 12, total: 80, available: true }, { subject: "maths", explained: 0, total: 0, available: false }];
  it("says explained of total per subject", () => {
    expect(ideasSentence(subjects, "english")).toBe("You can explain 12 of 80 ideas in Science!");
    expect(ideasSentence([{ subject: "science", explained: 1, total: 80, available: true }], "tanglish")).toBe("Science-la 80-la 1 idea explain panna mudiyum!");
    expect(ideasSentence(subjects, "tanglish")).toBe("Science-la 80-la 12 ideas explain panna mudiyum!");
    expect(ideasSentence(subjects, "tamil")).toContain("அறிவியல்");
    expect(ideasIsEmpty(subjects)).toBe(false);
  });
});

describe("mastery sentence", () => {
  it("lists only the buckets that have ideas, pluralised, and asks to revise", () => {
    expect(masterySentence({ strong: 0, getting_there: 1, needs_practice: 2 }, "tanglish")).toBe("1 idea getting there, 2 need practice. Revise pannalaama?");
    expect(masterySentence({ strong: 3, getting_there: 0, needs_practice: 2 }, "english")).toBe("3 ideas strong, 2 need practice. Shall we revise them?");
    expect(masterySentence({ strong: 1, getting_there: 1, needs_practice: 1 }, "english")).toBe("1 idea strong, 1 getting there, 1 needs practice. Shall we revise them?");
    expect(masteryParts({ strong: 0, getting_there: 2, needs_practice: 0 }, "tanglish")).toEqual({ text: "2 ideas getting there.", ask: "Revise pannalaama?" });
  });
  it("cheers instead of asking when every idea is strong", () => {
    expect(masterySentence({ strong: 2, getting_there: 0, needs_practice: 0 }, "tanglish")).toBe("2 ideas strong. Semma!");
    expect(reviseBucket({ strong: 2, getting_there: 0, needs_practice: 0 })).toBeNull();
    expect(reviseBucket({ strong: 2, getting_there: 1, needs_practice: 3 })).toBe("needs_practice");
  });
});

describe("growth sentence", () => {
  const w = (xs: number[]) => xs.map((x, i) => ({ week_start: `2026-10-${19 + i * 7}`, explained: x }));
  it("compares this week with the week before", () => {
    expect(growthSentence(w([0, 0, 1, 2, 3, 5]), "english")).toBe("You explained 5 ideas this week, 2 more than last week!");
    expect(growthSentence(w([0, 0, 1, 2, 3, 3]), "english")).toMatch(/same as last week/);
    expect(growthSentence(w([0, 0, 1, 4, 3, 2]), "tanglish")).toContain("Pona vaaram 3");
    expect(growthSentence(w([0, 6, 1, 0, 0, 0]), "english")).toBe("None yet this week. Your best week had 6, you can do it again!");
    expect(growthSentence(w([0, 0, 0, 0, 0, 1]), "english")).toBe("You explained 1 idea this week, 1 more than last week!");
    expect(growthSentence(w([0, 0, 0, 0, 0, 1]), "tanglish")).toBe("Indha vaaram 1 idea explain panna, pona vaaratha vida 1 adhigam!");
  });
  it("pluralises minutes in English", () => {
    expect(weekSentence(week([1, 0, 0, 0, 0, 0, 0], 0), "english")).toBe("You studied 1 minute this week. Great start!");
    expect(weekSentence(week([0, 0, 0, 0, 0, 0, 0], 1), "english")).toBe("No study yet this week. Last week you did 1 minute. Start today?");
  });
});
