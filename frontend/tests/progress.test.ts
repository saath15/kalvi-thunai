import { describe, expect, it } from "vitest";
import { badges, chapterCards, topicStatus, withAllUnits, xpOf, type Progress, type ProgressTopic, type Report } from "../src/lib/progress";
import type { Topic } from "../src/lib/api";

const topic = (id: string, chapter: number): Topic => ({ id, title_en: id, title_ta: "த", class: 8, chapter, chapter_title: `Ch${chapter}`, page: 1, key_ideas: [] });
const pt = (id: string, strong: number, total: number, attempts = 1, status = "covered"): ProgressTopic => ({
  topic_id: id, strong, total, ideas: Array.from({ length: total }, (_, i) => ({ idea_id: `${id}-${i}`, score: i < strong ? 0.8 : null, last_status: i < strong ? status : null, attempts: i < strong ? attempts : 0 })),
});

describe("home overview from real progress", () => {
  it("starts at zero: level 1, 0 XP, every badge not yet", () => {
    expect(xpOf(null)).toEqual({ xp: 0, level: 1, toNext: 10 });
    expect(badges(null, null).every((b) => !b.earned)).toBe(true);
  });

  it("XP counts explained ideas, a level every 10", () => {
    const p: Progress = { topics: [pt("a", 6, 6), pt("b", 5, 8)] };
    expect(xpOf(p)).toEqual({ xp: 11, level: 2, toNext: 9 });
  });

  it("topic status: new, in progress, done", () => {
    expect(topicStatus(undefined)).toBe("new");
    expect(topicStatus(pt("a", 0, 4))).toBe("new");
    expect(topicStatus(pt("a", 2, 4))).toBe("in_progress");
    expect(topicStatus(pt("a", 4, 4))).toBe("done");
  });

  it("chapter cards count done topics and roll up status", () => {
    const cards = chapterCards([topic("a", 1), topic("b", 1), topic("c", 2)], { topics: [pt("a", 4, 4), pt("b", 1, 4)] });
    expect(cards.map((c) => [c.key, c.done, c.topics.length, c.status])).toEqual([
      ["1", 1, 2, "in_progress"],
      ["2", 0, 1, "new"],
    ]);
  });

  it("every book unit becomes a chapter card; units without a pack say so", () => {
    const cards = chapterCards([topic("a", 1), topic("c", 3)], null);
    const all = withAllUnits(cards, [{ unit_no: 3, title: "Ch3", has_pack: true }, { unit_no: 1, title: "Ch1", has_pack: true }, { unit_no: 2, title: "Air", has_pack: false }]);
    expect(all.map((c) => [c.key, !!c.noPack])).toEqual([["1", false], ["2", true], ["3", false]]);
    expect(all[1].title).toBe("2. Air");
    expect(withAllUnits(cards, null)).toBe(cards);
  });

  it("badges come from real milestones", () => {
    const r = { sessions: 2, topics_taught: [], streak_days: 3, gaps: { found: 1, fixed: 1 } } as unknown as Report;
    const b = badges(r, { topics: [pt("a", 1, 4)] });
    expect(b.filter((x) => x.earned).map((x) => x.id)).toEqual(["first", "green", "streak3", "gap"]);
  });
});
