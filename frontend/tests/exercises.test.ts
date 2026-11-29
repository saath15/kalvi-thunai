import { describe, expect, it } from "vitest";
import { explainQuestion } from "../src/screens/Exercises";

describe("exercises", () => {
  it("asks the explain API with the question and lettered options", () => {
    const m = { unit_no: 1, part_no: 1, part_title: "Choose", kind: "mcq", q_no: 2, question: "SI unit of length?", options: ["metre", "gram"], page: 12 };
    expect(explainQuestion(m)).toBe("SI unit of length? (a) metre (b) gram");
    expect(explainQuestion({ ...m, options: [] })).toBe("SI unit of length?");
    expect(explainQuestion({ ...m, question: "x".repeat(600), options: [] })).toHaveLength(500);
  });
});
