import { describe, expect, it } from "vitest";
import { ApiError } from "../src/lib/api";
import { dayLabel, groupByDay, isMissing } from "../src/lib/pages";

describe("student pages helpers", () => {
  const now = new Date(2026, 10, 29, 18, 0).getTime();
  const at = (d: number, h = 10) => Math.floor(new Date(2026, 10, d, h, 0).getTime() / 1000);

  it("labels days", () => {
    expect(dayLabel(at(29), now)).toBe("Today");
    expect(dayLabel(at(28), now)).toBe("Yesterday");
    expect(dayLabel(at(20), now)).toMatch(/20 Nov/);
  });

  it("groups sessions by day, keeping order", () => {
    const g = groupByDay([{ started_at: at(29, 12) }, { started_at: at(29, 9) }, { started_at: at(28) }, { started_at: at(20) }], now);
    expect(g.map((x) => [x.day, x.items.length])).toEqual([["Today", 2], ["Yesterday", 1], [g[2].day, 1]]);
  });

  it("a route that is not built yet reads as coming soon, a real 404 does not", () => {
    expect(isMissing(new ApiError("not_ready", 404, "Not Found"))).toBe(true);
    expect(isMissing(new ApiError("not_found", 404, "gone", "not_found"))).toBe(false);
    expect(isMissing(new ApiError("server", 500, "x"))).toBe(false);
  });
});
