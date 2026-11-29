import { describe, expect, it } from "vitest";
import { closeTab, dayGroup, duration, groupSessions, openTab, type SessionItem } from "../src/lib/sessions";
import { parseWav } from "../src/voice/client";

const now = new Date(2026, 10, 29, 18, 0).getTime();
const at = (d: number, h = 10) => Math.floor(new Date(2026, 10, d, h).getTime() / 1000);
const s = (id: number, t: number): SessionItem => ({ id, title: `s${id}`, kind: "talk", pinned: false, started_at: t, live: false, turns: 2 });

describe("sessions", () => {
  it("groups by Today, Yesterday, This week and Older", () => {
    expect([29, 28, 24, 10].map((d) => dayGroup(at(d), now))).toEqual(["Today", "Yesterday", "This week", "Older"]);
    expect(groupSessions([s(1, at(29)), s(2, at(10)), s(3, at(29, 8)), s(4, at(28))], now).map((g) => [g.group, g.items.map((x) => x.id)])).toEqual([
      ["Today", [1, 3]],
      ["Yesterday", [4]],
      ["Older", [2]],
    ]);
  });

  it("keeps at most 5 open tabs and never drops the live one", () => {
    let t = ["live"];
    for (const id of ["1", "2", "3", "4", "5", "6"]) t = openTab(t, id);
    expect(t).toEqual(["live", "3", "4", "5", "6"]);
    expect(openTab(t, "4")).toBe(t);
    expect(closeTab(t, "4")).toEqual(["live", "3", "5", "6"]);
  });

  it("formats durations", () => {
    expect(duration(0)).toBe("");
    expect(duration(42)).toBe("42 s");
    expect(duration(1300)).toBe("21 min");
  });

  it("reads mono 16-bit PCM out of a WAV", () => {
    const n = 4;
    const buf = new ArrayBuffer(44 + n * 2);
    const v = new DataView(buf);
    const w = (o: number, t: string) => [...t].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
    w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true);
    v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 22050, true); v.setUint32(28, 44100, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, n * 2, true);
    [100, -100, 2000, -2000].forEach((x, i) => v.setInt16(44 + i * 2, x, true));
    const r = parseWav(buf);
    expect(r?.rate).toBe(22050);
    expect(Array.from(r!.pcm)).toEqual([100, -100, 2000, -2000]);
    expect(parseWav(new ArrayBuffer(10))).toBeNull();
  });
});
