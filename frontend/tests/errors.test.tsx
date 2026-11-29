// No internal error code, protocol name or server detail ever reaches the page.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup } from "@testing-library/react";

const { KNOWN_CODES, friendlyError } = await import("../src/lib/errors");
const { ApiError, describeError } = await import("../src/lib/api");

const CODE_RE = new RegExp(`\\b(${KNOWN_CODES.map((c) => c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})\\b`);

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("friendly error lines", () => {
  it("every known code has a line in every display language, and no line contains a code", () => {
    for (const code of KNOWN_CODES) for (const d of ["en", "ta", "tanglish"] as const) {
      const line = friendlyError(code, d);
      expect(line.length, `${code} ${d}`).toBeGreaterThan(5);
      expect(CODE_RE.test(line), `${code} ${d}: ${line}`).toBe(false);
      expect(line).not.toMatch(/[a-z]+_[a-z]+/);
    }
  });
  it("unknown codes and provider statuses get a calm generic line", () => {
    expect(friendlyError("brand_new_code", "en")).toBe("Something went wrong. Please try again.");
    expect(friendlyError("http_503", "en")).toMatch(/resting/);
  });
  it("describeError never returns a code or the server's detail", () => {
    for (const code of KNOWN_CODES) {
      const e = new ApiError("server", 500, code, code, { error: code, detail: "Traceback (most recent call last)" });
      const line = describeError(e).en;
      expect(CODE_RE.test(line), `${code}: ${line}`).toBe(false);
      expect(line).not.toMatch(/Traceback/);
    }
    expect(describeError(new ApiError("invalid", 422, "Pick a class between 6 and 10.", null, {})).en).toBe("Pick a class between 6 and 10.");
  });
});
