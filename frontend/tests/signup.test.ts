import { describe, expect, it } from "vitest";
import {
  applyParsed,
  applySuggestions,
  cleanPinInput,
  cleanUsernameInput,
  emptyDraft,
  firstInvalid,
  localUsername,
  NEVER_SPOKEN,
  nextStep,
  prevStep,
  progressFor,
  SPEAKABLE,
  STEP_ORDER,
  toSignupBody,
  validateStep,
  type SignupDraft,
} from "../src/lib/signup";

const full = (over: Partial<SignupDraft> = {}): SignupDraft => ({
  ...emptyDraft(),
  name: "Kavya",
  class: 9,
  school: "Govt HSS Madurai",
  medium: "tamil",
  talk: "tanglish",
  avatar: "leaf",
  username: "kavya",
  secret: "secret1",
  parentPin: "4821",
  parentPinConfirm: "4821",
  consent: true,
  ...over,
});

describe("step order", () => {
  it("asks one question per screen in the agreed order", () => {
    expect(STEP_ORDER).toEqual(["name", "class", "school", "board", "medium", "talk", "avatar", "username", "secret", "parentPin", "consent", "voiceCheck", "welcome"]);
  });
  it("walks forward and back", () => {
    expect(nextStep("name")).toBe("class");
    expect(nextStep("consent")).toBe("voiceCheck");
    expect(nextStep("welcome")).toBeNull();
    expect(prevStep("name")).toBeNull();
    expect(prevStep("class")).toBe("name");
  });
  it("progress runs 0 to 100", () => {
    expect(progressFor("name")).toBe(0);
    expect(progressFor("welcome")).toBe(100);
    expect(progressFor("avatar")).toBeGreaterThan(progressFor("talk"));
  });
  it("never lets a secret be spoken", () => {
    for (const s of ["secret", "parentPin"] as const) {
      expect(SPEAKABLE.has(s)).toBe(false);
      expect(NEVER_SPOKEN.has(s)).toBe(true);
    }
  });
});

describe("validation", () => {
  it("accepts a complete draft", () => {
    expect(firstInvalid(full(), "set")).toBeNull();
  });
  it("name: required, letters only, Tamil script allowed", () => {
    expect(validateStep("name", full({ name: "  " }))).toMatch(/name/);
    expect(validateStep("name", full({ name: "Kavya2" }))).toMatch(/letters/);
    expect(validateStep("name", full({ name: "கவியா" }))).toBeNull();
    expect(validateStep("name", full({ name: "x".repeat(41) }))).toMatch(/long/);
  });
  it("class must be 6 to 10", () => {
    expect(validateStep("class", full({ class: null }))).not.toBeNull();
    expect(validateStep("class", full({ class: 6 }))).toBeNull();
  });
  it("board: only TN State Board", () => {
    expect(validateStep("board", full({ board: "CBSE" }))).toMatch(/TN State Board/);
  });
  it("username format", () => {
    expect(validateStep("username", full({ username: "ab" }))).not.toBeNull();
    expect(validateStep("username", full({ username: "Kavya" }))).not.toBeNull();
    expect(validateStep("username", full({ username: "kavya_09" }))).toBeNull();
  });
  it("password needs 6 characters", () => {
    expect(validateStep("secret", full({ secret: "12345" }))).toMatch(/6/);
    expect(validateStep("secret", full({ secret: "123456" }))).toBeNull();
  });
  it("PIN only for class 6-7 and exactly 4 digits", () => {
    expect(validateStep("secret", full({ class: 6, credentialType: "pin", secret: "1234" }))).toBeNull();
    expect(validateStep("secret", full({ class: 7, credentialType: "pin", secret: "123" }))).toMatch(/4 numbers/);
    expect(validateStep("secret", full({ class: 9, credentialType: "pin", secret: "1234" }))).toMatch(/Class 6 and 7/);
  });
  it("parent PIN: set mode needs a matching confirm; verify mode does not", () => {
    expect(validateStep("parentPin", full({ parentPinConfirm: "0000" }), "set")).toMatch(/match/);
    expect(validateStep("parentPin", full({ parentPinConfirm: "" }), "verify")).toBeNull();
    expect(validateStep("parentPin", full({ parentPin: "12a4" }), "verify")).toMatch(/4 numbers/);
  });
  it("consent is required", () => {
    expect(validateStep("consent", full({ consent: false }))).not.toBeNull();
    expect(firstInvalid(full({ consent: false }), "set")).toBe("consent");
  });
});

describe("username suggestions", () => {
  it("fills the first valid server suggestion", () => {
    expect(applySuggestions(full({ username: "", usernameEdited: false }), ["Bad Name", "kavya9", "kavya_1"]).username).toBe("kavya9");
  });
  it("never overwrites a username the student typed", () => {
    expect(applySuggestions(full({ username: "mine", usernameEdited: true }), ["kavya9"]).username).toBe("mine");
  });
  it("falls back to the Latin letters of the name when the server has nothing", () => {
    expect(applySuggestions(full({ name: "Kavya R", username: "", usernameEdited: false }), []).username).toBe("kavyar");
    expect(localUsername("கவியா")).toBe("");
  });
  it("cleans typed input", () => {
    expect(cleanUsernameInput("Kav ya!_9")).toBe("kavya_9");
    expect(cleanPinInput("12a345")).toBe("1234");
  });
});

describe("payload", () => {
  it("maps the draft onto the API contract", () => {
    const body = toSignupBody(full({ name: " Kavya ", school: " Govt HSS " }));
    expect(body).toMatchObject({ display_name: "Kavya", class: 9, school: "Govt HSS", board: "TN_STATE_BOARD", medium: "tamil", talk_language: "tanglish", avatar: "leaf", username: "kavya", credential_type: "password", parent_pin: "4821", parent_consent: true });
  });
  it("downgrades a stale PIN choice to password above class 7", () => {
    expect(toSignupBody(full({ class: 8, credentialType: "pin", secret: "abcdef" })).credential_type).toBe("password");
  });
  it("coerces parsed spoken answers", () => {
    const d = full();
    expect(applyParsed("class", "8", d)).toMatchObject({ class: 8 });
    expect(applyParsed("class", 11, d)).toBeNull();
    expect(applyParsed("talk", "tanglish", d)).toEqual({ talk: "tanglish" });
    expect(applyParsed("secret", "1234", d)).toBeNull();
  });
});
