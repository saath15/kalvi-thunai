// Sign-up: one short screen. Pure functions (validation, usernames, the request body) so they are
// unit tested. Everything not asked here (school, medium, avatar, voice speed, parent PIN) gets a
// default on the server and is changed later in Settings.
import type { CredentialType, Medium, SignupBody, TalkLanguage } from "./api";

export interface SignupDraft {
  name: string;
  class: number | null;
  /** The book medium: it picks the books and, unless a language was chosen, how Thunai talks. */
  medium: Medium | null;
  username: string;
  usernameEdited: boolean;
  credentialType: CredentialType;
  secret: string;
  consent: boolean;
  /** Only asked when this device's family already has a parent PIN. */
  parentPin: string;
  /** The language the student picked on the first screen, if they touched the switch. */
  talk: TalkLanguage | null;
}

export const emptyDraft = (): SignupDraft => ({
  name: "",
  class: null,
  medium: null,
  username: "",
  usernameEdited: false,
  credentialType: "password",
  secret: "",
  consent: false,
  parentPin: "",
  talk: null,
});

export type Field = "name" | "class" | "medium" | "username" | "secret" | "consent" | "parentPin";
export const PIN_CLASSES = new Set([6, 7]);
export const pinAllowed = (cls: number | null) => cls !== null && PIN_CLASSES.has(cls);

const NAME_RE = /^[\p{L}\p{M}][\p{L}\p{M} .'-]*$/u;
export const USERNAME_RE = /^[a-z0-9][a-z0-9_.]{2,19}$/;
const PIN_RE = /^\d{4}$/;

export const cleanPinInput = (v: string) => v.replace(/\D/g, "").slice(0, 4);
export const cleanUsernameInput = (v: string) => v.toLowerCase().replace(/[^a-z0-9_.]/g, "").slice(0, 20);

/** A username from the name, used until the server suggests a free one. */
export function localUsername(name: string): string {
  const base = cleanUsernameInput(name.normalize("NFKD").split(/\s+/)[0] ?? "").replace(/^[_.]+/, "");
  return base.length >= 3 ? base : base ? `${base}${"student".slice(0, 7)}`.slice(0, 20) : "";
}

/** Keep a typed username; otherwise take the first free suggestion. */
export function applySuggestions(d: SignupDraft, suggestions: string[]): Partial<SignupDraft> {
  if (d.usernameEdited && d.username) return {};
  const next = suggestions[0] ?? localUsername(d.name);
  return next ? { username: next } : {};
}

/** What is still wrong, by field (English, short). An empty object means ready to create. */
export function validate(d: SignupDraft, needsParentPin: boolean): Partial<Record<Field, string>> {
  const out: Partial<Record<Field, string>> = {};
  const name = d.name.trim();
  if (!name) out.name = "Please tell us your name.";
  else if (name.length > 40) out.name = "That name is too long (40 letters at most).";
  else if (!NAME_RE.test(name)) out.name = "Use letters only, no numbers.";
  if (d.class === null || d.class < 6 || d.class > 10) out.class = "Pick your class (6 to 10).";
  if (!d.medium) out.medium = "Pick your book medium.";
  if (!USERNAME_RE.test(d.username)) out.username = "3 to 20 small letters, numbers, _ or . (start with a letter or number).";
  if (d.credentialType === "pin") {
    if (!pinAllowed(d.class)) out.secret = "A PIN is only for Class 6 and 7. Please use a password.";
    else if (!PIN_RE.test(d.secret)) out.secret = "The PIN must be exactly 4 numbers.";
  } else if (d.secret.length < 6) out.secret = "The password needs at least 6 characters.";
  else if (d.secret.length > 128) out.secret = "That password is too long.";
  if (!d.consent) out.consent = "A parent needs to agree before we continue.";
  if (needsParentPin && !PIN_RE.test(d.parentPin)) out.parentPin = "The parent PIN is 4 numbers.";
  return out;
}

export function toSignupBody(d: SignupDraft, needsParentPin: boolean): SignupBody {
  return {
    display_name: d.name.trim(),
    class: d.class ?? 0,
    medium: d.medium ?? "english",
    talk_language: d.talk ?? (d.medium === "tamil" ? "tamil" : "english"),
    username: d.username,
    credential_type: d.credentialType,
    secret: d.secret,
    parent_consent: true,
    ...(needsParentPin ? { parent_pin: d.parentPin } : {}),
  };
}

/** A spoken answer parsed by the server, applied to the form. */
export function applyParsed(field: "name" | "class", value: unknown): Partial<SignupDraft> | null {
  if (field === "name") {
    const name = String(value ?? "").trim();
    return name && NAME_RE.test(name) ? { name } : null;
  }
  const cls = Number(value);
  return Number.isInteger(cls) && cls >= 6 && cls <= 10 ? { class: cls } : null;
}
