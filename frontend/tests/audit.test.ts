import { describe, expect, it } from "vitest";
import { relativeTime } from "../src/components/AuditCard";

describe("relativeTime for the sign-in attempts card", () => {
  const now = Date.parse("2026-11-28T12:00:00Z");
  it.each([
    ["2026-11-28T11:59:30Z", "just now"],
    ["2026-11-28T11:59:00Z", "1 minute ago"],
    ["2026-11-28T11:15:00Z", "45 minutes ago"],
    ["2026-11-28T09:00:00Z", "3 hours ago"],
    ["2026-11-27T10:00:00Z", "yesterday"],
    ["2026-11-25T12:00:00Z", "3 days ago"],
  ])("%s -> %s", (iso, want) => {
    expect(relativeTime(iso, now)).toBe(want);
  });
  it("is empty for a bad timestamp", () => {
    expect(relativeTime("not a date", now)).toBe("");
  });
});
