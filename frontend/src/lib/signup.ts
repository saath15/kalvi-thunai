// Sign-up steps: order, validation and payload building. Pure functions so they are unit tested.
import { TN_BOARD, type CredentialType, type Medium, type SignupBody, type TalkLanguage } from "./api";
import { AVATAR_IDS } from "./avatars";

export const STEP_ORDER = [
  "name",
  "class",
  "school",
  "board",
  "medium",
  "talk",
  "avatar",
  "username",
  "secret",
  "parentPin",
  "consent",
  "voiceCheck",
  "welcome",
] as const;

export type StepId = (typeof STEP_ORDER)[number];

/** Steps whose answer may be spoken. Passwords and PINs are typed only, never spoken. */
export const SPEAKABLE: ReadonlySet<StepId> = new Set<StepId>(["name", "class", "school", "medium", "talk"]);
export const NEVER_SPOKEN: ReadonlySet<StepId> = new Set<StepId>(["secret", "parentPin", "username"]);

export interface SignupDraft {
  name: string;
  class: number | null;
  school: string;
  board: string;
  medium: Medium | null;
  talk: TalkLanguage | null;
  avatar: string | null;
  username: string;
  usernameEdited: boolean;
  credentialType: CredentialType;
  secret: string;
  parentPin: string;
  parentPinConfirm: string;
  consent: boolean;
  voiceChecked: boolean;
}

export const emptyDraft = (): SignupDraft => ({
  name: "",
  class: null,
  school: "",
  board: TN_BOARD,
  medium: null,
  talk: null,
  avatar: null,
  username: "",
  usernameEdited: false,
  credentialType: "password",
  secret: "",
  parentPin: "",
  parentPinConfirm: "",
  consent: false,
  voiceChecked: false,
});

/** Parent PIN is set once per family. "set" for the first child, "verify" afterwards. */
export type ParentPinMode = "set" | "verify";

export const PIN_CLASSES = new Set([6, 7]);
export const pinAllowed = (cls: number | null) => cls !== null && PIN_CLASSES.has(cls);

const NAME_RE = /^[\p{L}\p{M}][\p{L}\p{M} .'-]*$/u;
export const USERNAME_RE = /^[a-z0-9][a-z0-9_.]{2,19}$/;
const PIN_RE = /^\d{4}$/;

/** Returns an error message (English, short) or null when the step's answer is fine. */
export function validateStep(step: StepId, d: SignupDraft, mode: ParentPinMode = "set"): string | null {
  switch (step) {
    case "name": {
      const n = d.name.trim();
      if (!n) return "Please tell us your name.";
      if (n.length > 40) return "That name is too long (40 letters at most).";
      if (!NAME_RE.test(n)) return "Use letters only, no numbers.";
      return null;
    }
    case "class":
      return d.class !== null && d.class >= 6 && d.class <= 10 ? null : "Pick your class (6 to 10).";
    case "school": {
      const s = d.school.trim();
      if (s.length < 2) return "Please type your school name.";
      if (s.length > 80) return "That school name is too long.";
      return null;
    }
    case "board":
      return d.board === TN_BOARD ? null : "Only the TN State Board is ready now.";
    case "medium":
      return d.medium ? null : "Pick Tamil or English medium.";
    case "talk":
      return d.talk ? null : "Pick how Kalvi Thunai should talk to you.";
    case "avatar":
      return d.avatar && AVATAR_IDS.includes(d.avatar) ? null : "Pick an avatar.";
    case "username":
      if (!d.username) return "Pick a username.";
      return USERNAME_RE.test(d.username) ? null : "3 to 20 small letters, numbers, _ or . (start with a letter or number).";
    case "secret":
      if (d.credentialType === "pin") {
        if (!pinAllowed(d.class)) return "A PIN is only for Class 6 and 7. Please use a password.";
        return PIN_RE.test(d.secret) ? null : "The PIN must be exactly 4 numbers.";
      }
      if (d.secret.length < 6) return "The password needs at least 6 characters.";
      if (d.secret.length > 128) return "That password is too long.";
      return null;
    case "parentPin":
      if (!PIN_RE.test(d.parentPin)) return "The parent PIN is 4 numbers.";
      if (mode === "set" && d.parentPin !== d.parentPinConfirm) return "The two PINs do not match.";
      return null;
    case "consent":
      return d.consent ? null : "A parent needs to agree before we continue.";
    case "voiceCheck":
    case "welcome":
      return null;
  }
}

export const stepIndex = (s: StepId) => STEP_ORDER.indexOf(s);
export const nextStep = (s: StepId): StepId | null => STEP_ORDER[stepIndex(s) + 1] ?? null;
export const prevStep = (s: StepId): StepId | null => (stepIndex(s) > 0 ? STEP_ORDER[stepIndex(s) - 1] : null);
/** Progress 0..100 for the bar; the welcome screen counts as done. */
export const progressFor = (s: StepId) => Math.round((stepIndex(s) / (STEP_ORDER.length - 1)) * 100);

/** First step whose answer is missing or wrong (used before submitting). */
export function firstInvalid(d: SignupDraft, mode: ParentPinMode): StepId | null {
  for (const s of STEP_ORDER) if (validateStep(s, d, mode)) return s;
  return null;
}

/** Local fallback when the server cannot suggest: Latin letters of the name, lowercased. */
export function localUsername(name: string): string {
  const base = name
    .normalize("NFKD")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "")
    .slice(0, 16);
  return base.length >= 3 ? base : "";
}

/**
 * Decides what the username box shows after suggestions arrive. Once the student types their
 * own username we never overwrite it.
 */
export function applySuggestions(d: SignupDraft, suggestions: string[]): Pick<SignupDraft, "username"> {
  if (d.usernameEdited && d.username) return { username: d.username };
  const valid = suggestions.filter((s) => USERNAME_RE.test(s));
  return { username: valid[0] ?? (d.username || localUsername(d.name)) };
}

/** Lowercases and strips characters a username cannot have, as the student types. */
export const cleanUsernameInput = (v: string) => v.toLowerCase().replace(/[^a-z0-9_.]/g, "").slice(0, 20);
export const cleanPinInput = (v: string) => v.replace(/\D/g, "").slice(0, 4);

export function toSignupBody(d: SignupDraft): SignupBody {
  return {
    display_name: d.name.trim(),
    class: d.class as number,
    school: d.school.trim(),
    board: d.board,
    medium: d.medium as Medium,
    talk_language: d.talk as TalkLanguage,
    avatar: d.avatar as string,
    username: d.username,
    credential_type: d.credentialType === "pin" && pinAllowed(d.class) ? "pin" : "password",
    secret: d.secret,
    parent_pin: d.parentPin,
    parent_consent: true,
  };
}

/** Coerces a value from /api/onboarding/parse into the draft field for that step. */
export function applyParsed(step: StepId, value: unknown, d: SignupDraft): Partial<SignupDraft> | null {
  switch (step) {
    case "name":
      return typeof value === "string" && value.trim() ? { name: value.trim().slice(0, 40) } : null;
    case "class": {
      const n = typeof value === "number" ? value : Number(value);
      return Number.isInteger(n) && n >= 6 && n <= 10 ? { class: n, credentialType: pinAllowed(n) ? d.credentialType : "password" } : null;
    }
    case "school":
      return typeof value === "string" && value.trim().length >= 2 ? { school: value.trim().slice(0, 80) } : null;
    case "medium":
      return value === "tamil" || value === "english" ? { medium: value } : null;
    case "talk":
      return value === "tamil" || value === "tanglish" || value === "english" ? { talk: value } : null;
    default:
      return null;
  }
}
