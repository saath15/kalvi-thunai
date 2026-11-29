import { describe, expect, it, vi } from "vitest";
import { initialLesson, lessonReducer, toLeaves, type LessonAction, type LessonState } from "../src/lesson/reducer";
import { loadTopics } from "../src/lib/topics";
import type { Topic, TopicsResponse } from "../src/lib/api";

const run = (events: LessonAction[], from: LessonState = initialLesson) => events.reduce(lessonReducer, from);
const seeded = run([
  {
    type: "local.start",
    topic: { topic_id: "c8-8.3", title_en: "NASA", page: 90 },
    ideas: [
      { id: "i1", en: "one", status: "missing" },
      { id: "i2", en: "two", status: "missing" },
      { id: "i3", en: "three", status: "missing" },
    ],
  },
]);

describe("lesson reducer", () => {
  it("starts with the seeded topic and grey ideas", () => {
    expect(seeded.phase).toBe("starting");
    expect(seeded.ideas.map((i) => i.status)).toEqual(["missing", "missing", "missing"]);
  });

  it("collects story sentences in order as they are spoken", () => {
    const s = run(
      [
        { type: "lesson.state", step: "story" },
        { type: "lesson.story_start", covers: ["i1"], total: 3, story: 0 },
        { type: "lesson.story", index: 1, total: 3, idea_ids: ["i1"], text: "second" },
        { type: "lesson.story", index: 0, total: 3, idea_ids: [], text: "first" },
        { type: "lesson.story", index: 1, total: 3, idea_ids: ["i1"], text: "second" },
      ],
      seeded,
    );
    expect(s.phase).toBe("running");
    expect(s.story.map((x) => x.text)).toEqual(["first", "second"]);
    expect(s.storyTotal).toBe(3);
  });

  it("scores, then the gap loop turns ideas greener", () => {
    let s = run(
      [
        { type: "lesson.state", step: "teach" },
        { type: "lesson.thinking" },
        { type: "lesson.scores", source: "llm", transcript: "naasa space", ideas: [
          { idea_id: "i1", status: "covered", evidence: "naasa" },
          { idea_id: "i2", status: "partly", evidence: "space" },
          { idea_id: "i3", status: "missing", evidence: "" },
        ] },
      ],
      seeded,
    );
    expect(s.thinking).toBe(false);
    expect(s.transcript).toBe("naasa space");
    expect(s.ideas.map((i) => i.status)).toEqual(["covered", "partly", "missing"]);
    s = run(
      [
        { type: "lesson.gap_kind", idea_id: "i3", told: false },
        { type: "lesson.gap_idea", idea_id: "i3", attempt: 2 },
        { type: "lesson.mini_story", idea_id: "i3", text: "small story" },
        { type: "lesson.idea_update", idea_id: "i3", status: "covered" },
      ],
      s,
    );
    expect(s.gapIdea).toEqual({ idea_id: "i3", attempt: 2, told: false });
    expect(s.miniStory?.text).toBe("small story");
    expect(s.ideas.find((i) => i.id === "i3")?.status).toBe("covered");
    expect(s.ideas.find((i) => i.id === "i3")?.first_status).toBe("missing");
  });

  it("live scores turn ideas green while teaching, never back to grey; term cards are kept", () => {
    let s = run([{ type: "lesson.live_scores", ideas: [{ idea_id: "i1", status: "covered", evidence: "naasa" }, { idea_id: "i2", status: "partly" }] }], seeded);
    expect(s.ideas.map((i) => i.status)).toEqual(["covered", "partly", "missing"]);
    s = run([{ type: "lesson.live_scores", ideas: [{ idea_id: "i1", status: "missing" }] }], s);
    expect(s.ideas[0].status).toBe("covered");
    s = run([{ type: "lesson.term_cards", terms: [{ en: "Space agency", ta: "விண்வெளி நிறுவனம்" }, { ta: "no en" }] }], s);
    expect(s.terms).toEqual([{ en: "Space agency", ta: "விண்வெளி நிறுவனம்" }]);
  });

  it("ignores unknown statuses and keeps them grey", () => {
    const s = run([{ type: "lesson.idea_update", idea_id: "i1", status: "great" }], seeded);
    expect(s.ideas[0].status).toBe("missing");
  });

  it("tracks an early-class gap and its fix", () => {
    const s = run(
      [
        { type: "lesson.gap_found", idea_id: "i2", label: "Class 7 > Light", reason: "never seen", prerequisite: { id: "c7-3.1", title_en: "Light" }, fixed: false },
        { type: "lesson.prerequisite", card: { id: "c7-3.1" }, label: "Class 7 > Light" },
        { type: "lesson.story", index: 0, text: "basic", idea_ids: [], prerequisite: "c7-3.1" },
        { type: "lesson.gap_fixed", idea_id: "i2", section_id: "c7-3.1", gap_id: 1 },
      ],
      seeded,
    );
    expect(s.gaps).toHaveLength(1);
    expect(s.gaps[0].label).toBe("Class 7 > Light");
    expect(s.gaps[0].fixed).toBe(true);
    expect(s.storyIsPrerequisite).toBe(true);
  });

  it("keeps the ladder explanation with level and page chips", () => {
    const s = run([{ type: "lesson.explain", idea_id: "i1", level: 2, level_name: "everyday", sentences: ["a", 3, "b"], steps: [], pages: [90, "x"], can_simplify: true }], seeded);
    expect(s.explain?.sentences).toEqual(["a", "b"]);
    expect(s.explain?.pages).toEqual([90]);
    expect(s.explain?.level).toBe(2);
  });

  it("finish: the idea map replaces ideas and marks the lesson finished; done records saved", () => {
    const s = run(
      [
        { type: "lesson.idea_map", topic: { id: "c8-8.3", title_en: "NASA" }, page: 90, ideas: [{ idea_id: "i1", en: "one", ta: "ஒன்று", status: "covered", first_status: "partly", evidence: "x", page: 90 }], gaps: [] },
        { type: "lesson.done", stopped: null, saved: true, topic_id: "c8-8.3" },
      ],
      seeded,
    );
    expect(s.finished).toBe(true);
    expect(s.phase).toBe("done");
    expect(s.done?.saved).toBe(true);
    expect(toLeaves(s.ideas)).toEqual([{ id: "i1", en: "one", ta: "ஒன்று", status: "covered", page: 90 }]);
  });

  it("distress pauses until resumed; STT down shows cards and a retry", () => {
    let s = run([{ type: "lesson.distress", helpline: "14416", service: "Tele-MANAS" }], seeded);
    expect(s.distress).toEqual({ helpline: "14416", service: "Tele-MANAS" });
    expect(s.paused).toBe(true);
    s = run([{ type: "lesson.resumed" }], s);
    expect(s.distress).toBeNull();
    expect(s.paused).toBe(false);
    s = run([{ type: "lesson.stt_down", cards: [{ topic_id: "a" }, { topic_id: "b" }, { topic_id: "c" }, { topic_id: "d" }], retry: true }], s);
    expect(s.sttDown).toBe(true);
    expect(s.cards).toHaveLength(3);
    expect(run([{ type: "lesson.stt_up" }], s).sttDown).toBe(false);
  });

  it("noise and nudge become notices", () => {
    expect(run([{ type: "lesson.noise" }], seeded).notice?.kind).toBe("noise");
    expect(run([{ type: "lesson.nudge" }], seeded).notice?.kind).toBe("nudge");
  });

  it("a crash is an error state, not a blank screen", () => {
    expect(run([{ type: "lesson.error", detail: "RuntimeError" }], seeded)).toMatchObject({ phase: "error", error: "RuntimeError" });
  });
});

describe("loadTopics", () => {
  const t = (id: string, cls = 8): Topic => ({ id, title_en: id, title_ta: "த", class: cls, chapter: 1, page: 1, key_ideas: [] });
  const resp = (topics: Topic[]): TopicsResponse => ({ count: topics.length, topics });

  it("uses the class and medium filter", async () => {
    const load = vi.fn().mockResolvedValueOnce(resp([t("a"), t("b")]));
    expect(await loadTopics(load, 8, "english")).toEqual({ topics: [t("a"), t("b")], otherMedium: false });
    expect(load).toHaveBeenCalledWith(8, "english");
  });

  it("falls back to the class's other-medium book and says so", async () => {
    const load = vi.fn().mockResolvedValueOnce(resp([])).mockResolvedValueOnce(resp([t("a"), t("x", 9)]));
    expect(await loadTopics(load, 8, "tamil")).toEqual({ topics: [t("a")], otherMedium: true });
    expect(load).toHaveBeenLastCalledWith(8);
  });

  it("is honestly empty when the class has no book at all", async () => {
    const load = vi.fn().mockResolvedValue(resp([]));
    expect(await loadTopics(load, 6, "tamil")).toEqual({ topics: [], otherMedium: false });
  });
});
