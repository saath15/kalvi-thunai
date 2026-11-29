import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, describeError, normaliseProfiles, normaliseSuggestions, toApiError } from "../src/lib/api";

const res = (status: number, headers: Record<string, string> = {}) => new Response(null, { status, headers });

describe("error mapping", () => {
  it.each([
    [401, { error: "wrong_secret", message: "Wrong", attempts_left: 2 }, "unauthorized"],
    [403, { error: "wrong_parent_pin" }, "forbidden"],
    [404, { error: "no_profile" }, "not_found"],
    [404, { detail: "Not Found" }, "not_ready"],
    [405, { detail: "Method Not Allowed" }, "not_ready"],
    [409, { error: "username_taken", suggestions: ["a1", "a2"] }, "conflict"],
    [422, { error: "board_coming_soon" }, "invalid"],
    [429, { error: "locked", retry_after: 120 }, "locked"],
    [503, { error: "key not set" }, "key_not_set"],
    [503, { detail: "search index is not built" }, "unavailable"],
    [500, {}, "server"],
  ])("%i %o -> %s", (status, body, kind) => {
    expect(toApiError(res(status), body).kind).toBe(kind);
  });

  it("keeps code, English and Tamil messages, attempts and suggestions", () => {
    const e = toApiError(res(409), { error: "username_taken", message: "Taken", message_ta: "இருக்கு", suggestions: ["kavya9", 3] });
    expect(e.code).toBe("username_taken");
    expect(e.message).toBe("Taken");
    expect(e.messageTa).toBe("இருக்கு");
    expect(e.suggestions).toEqual(["kavya9"]);
    expect(toApiError(res(401), { error: "wrong_secret", attempts_left: 3 }).attemptsLeft).toBe(3);
  });

  it("reads lockout time from the body or the Retry-After header", () => {
    expect(toApiError(res(429), { error: "locked", retry_after: 90 }).retryAfter).toBe(90);
    expect(toApiError(res(429, { "Retry-After": "45" }), { error: "locked" }).retryAfter).toBe(45);
    expect(describeError(toApiError(res(429), { retry_after: 120 })).en).toMatch(/2 minutes/);
  });
});

describe("request", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends same-origin credentials and JSON", async () => {
    const f = vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: 1 }), { status: 200 }));
    vi.stubGlobal("fetch", f);
    await api.login({ profile_id: 1 }, "secret1");
    const [url, init] = f.mock.calls[0];
    expect(url).toBe("/api/login");
    expect(init.credentials).toBe("same-origin");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ profile_id: 1, secret: "secret1" });
  });

  it("passes class and medium to /api/topics", async () => {
    const f = vi.fn().mockResolvedValue(new Response(JSON.stringify({ count: 0, topics: [] }), { status: 200 }));
    vi.stubGlobal("fetch", f);
    await api.topics(8, "tamil");
    expect(f.mock.calls[0][0]).toBe("/api/topics?class=8&medium=ta");
  });

  it("maps a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(api.me()).rejects.toMatchObject({ kind: "network" });
  });

  it("maps a 503 key-not-set from onboarding parse", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: "key not set" }), { status: 503 })));
    const err = await api.parseOnboarding("name", "en peru Kavya").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.kind).toBe("key_not_set");
  });

  it("username-suggest handling: normalises shapes", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ suggestions: ["kavya", "kavya", " kavya9 ", 7] }), { status: 200 })));
    expect(await api.usernameSuggest("Kavya")).toEqual(["kavya", "kavya9"]);
    expect(normaliseSuggestions({ username: "arun" })).toEqual(["arun"]);
    expect(normaliseSuggestions(["a1", "a2", "a3", "a4", "a5", "a6"])).toHaveLength(5);
    expect(normaliseSuggestions(null)).toEqual([]);
  });

  it("normalises the profiles list", () => {
    expect(normaliseProfiles([]).profiles).toEqual([]);
    expect(normaliseProfiles({ profiles: [{ id: 1 }], family_has_parent_pin: true }).family_has_parent_pin).toBe(true);
    expect(normaliseProfiles(null).profiles).toEqual([]);
  });
});
