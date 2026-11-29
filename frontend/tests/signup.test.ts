import { describe, expect, it } from "vitest";
import { applyParsed, applySuggestions, cleanPinInput, cleanUsernameInput, emptyDraft, localUsername, toSignupBody, validate, type SignupDraft } from "../src/lib/signup";

const full = (over: Partial<SignupDraft> = {}): SignupDraft => ({
  ...emptyDraft(),
  name: "Kavya",
  class: 9,
  medium: "english",
  username: "kavya",
  secret: "secret1",
  consent: true,
  talk: "tanglish",
  ...over,
});

describe("one short screen", () => {
  it("name, class, username, password and consent are all it needs", () => {
    expect(validate(full(), false)).toEqual({});
    expect(Object.keys(validate(emptyDraft(), false)).sort()).toEqual(["class", "consent", "medium", "name", "secret", "username"]);
  });
  it("name: letters only, Tamil script allowed", () => {
    expect(validate(full({ name: "Kavya2" }), false).name).toMatch(/letters/);
    expect(validate(full({ name: "கவியா" }), false).name).toBeUndefined();
    expect(validate(full({ name: "x".repeat(41) }), false).name).toMatch(/long/);
  });
  it("a PIN only for Class 6 and 7", () => {
    expect(validate(full({ credentialType: "pin", secret: "1234" }), false).secret).toMatch(/Class 6 and 7/);
    expect(validate(full({ class: 6, credentialType: "pin", secret: "1234" }), false).secret).toBeUndefined();
    expect(validate(full({ class: 6, credentialType: "pin", secret: "12" }), false).secret).toMatch(/4 numbers/);
  });
  it("the parent PIN is asked only when the family has one", () => {
    expect(validate(full(), true).parentPin).toMatch(/4 numbers/);
    expect(validate(full({ parentPin: "4821" }), true)).toEqual({});
  });
  it("username format", () => {
    expect(validate(full({ username: "ab" }), false).username).toBeDefined();
    expect(validate(full({ username: "Kavya" }), false).username).toBeDefined();
  });
});

describe("helpers", () => {
  it("cleans inputs", () => {
    expect(cleanPinInput("1a2b345")).toBe("1234");
    expect(cleanUsernameInput("Kavya Rani!")).toBe("kavyarani");
    expect(localUsername("Kavya Rani")).toBe("kavya");
  });
  it("keeps a typed username, else takes the suggestion", () => {
    expect(applySuggestions(full({ usernameEdited: true }), ["x1"])).toEqual({});
    expect(applySuggestions(full(), ["kavya9"])).toEqual({ username: "kavya9" });
  });
  it("applies a spoken answer only when it makes sense", () => {
    expect(applyParsed("class", 9)).toEqual({ class: 9 });
    expect(applyParsed("class", 3)).toBeNull();
    expect(applyParsed("name", " Meena ")).toEqual({ name: "Meena" });
    expect(applyParsed("name", "123")).toBeNull();
  });
});

describe("the book medium", () => {
  it("decides the talk language unless one was chosen", () => {
    expect(toSignupBody(full({ talk: null, medium: "tamil" }), false).talk_language).toBe("tamil");
    expect(toSignupBody(full({ talk: null, medium: "english" }), false).talk_language).toBe("english");
    expect(toSignupBody(full({ talk: "tanglish", medium: "tamil" }), false).talk_language).toBe("tanglish");
  });
});

describe("the request", () => {
  it("sends only what was asked; the rest gets server defaults", () => {
    expect(toSignupBody(full(), false)).toEqual({
      display_name: "Kavya", class: 9, medium: "english", talk_language: "tanglish", username: "kavya",
      credential_type: "password", secret: "secret1", parent_consent: true,
    });
    expect(toSignupBody(full({ parentPin: "4821" }), true).parent_pin).toBe("4821");
  });
});
