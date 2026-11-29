// Thin typed client for the FastAPI backend. Sessions are httpOnly cookies, so every call sends
// credentials: "same-origin" and nothing secret is ever kept in JS storage.
// Contract: docs/api-auth.md (auth-profiles branch), app/book/api.py, app/main.py.

import { friendlyError, KNOWN_CODES, looksLikeCode } from "./errors";
import { getCurrentDisplay, translate } from "@/i18n";

export type CredentialType = "password" | "pin";
export type Medium = "tamil" | "english";
/** Talk language. tamil, tanglish and english also set the screen language; the other four are talk only. */
export type TalkLanguage = "tamil" | "tanglish" | "english" | "hindi" | "telugu" | "malayalam" | "kannada";
export const TN_BOARD = "TN_STATE_BOARD";

export interface ProfileCard {
  id: string | number;
  display_name: string;
  avatar: string;
  class: number;
  credential_type: CredentialType;
  /** A fictional student of the evaluation demo family (sample data). */
  sample?: boolean;
}

export interface Me extends ProfileCard {
  school?: string;
  board?: string;
  medium?: Medium;
  talk_language?: TalkLanguage;
  username?: string;
  voice_speed?: number;
  pin_allowed?: boolean;
  /** docs/api-pages.md: proposed; ignored by servers that do not have them yet. */
  talk_style?: "friend" | "teacher";
  start_language?: "auto" | "tamil" | "english";
  theme?: "light" | "dark" | "system";
  voice_name?: "Charon" | "Aoede";
  /** What this student calls the study friend ("Thunai" unless they chose). */
  assistant_name?: string;
  parent_consent?: boolean;
}

export interface ProfilesResponse {
  profiles: ProfileCard[];
  family_has_parent_pin: boolean;
}

export interface SignupBody {
  display_name: string;
  class: number;
  school?: string;
  board?: string;
  medium?: Medium;
  talk_language: TalkLanguage;
  avatar?: string;
  username: string;
  credential_type: CredentialType;
  secret: string;
  parent_pin?: string;
  parent_consent: true;
}

/** Public features (GET /api/features): no provider names, no versions, no key values. */
export interface Health {
  demo_mode: boolean;
  /** `voice` and `ai` say whether the voice and AI features have what they need. */
  keys: Record<string, boolean>;
  budget_exhausted?: boolean;
  /** The speaking voice can be chosen in Settings. */
  voice_choice?: boolean;
}

export interface KeyIdea {
  id: string;
  en: string;
  ta: string;
  probe_ta: string;
  terms: string[];
  page?: number | null;
}

export interface Topic {
  id: string;
  title_en: string;
  title_ta: string;
  class: number;
  chapter: number | string;
  chapter_title?: string | null;
  page: number;
  key_ideas: KeyIdea[];
  prerequisites?: string[];
  /** Book medium: "en" or "ta". */
  medium?: string | null;
  pages?: number[];
}

export interface TopicsResponse {
  count: number;
  topics: Topic[];
  note?: string;
}

export interface AuditEvent {
  ts: string;
  first_ts?: string | null;
  kind: string;
  subject?: string | null;
  ip_hash?: string | null;
  count?: number | null;
  profile_id?: number | string | null;
}

export interface ParseResult {
  value: unknown;
  readback_ta: string;
  confidence: number;
  step?: string;
  /** The answer was not understood: speak readback_ta and ask again. */
  needs_retry?: boolean;
}

/** What went wrong, in a shape the screens can switch on. */
export type ApiErrorKind =
  | "network" // server unreachable
  | "unauthorized" // 401: not logged in or wrong secret
  | "forbidden" // 403: wrong parent PIN, bad origin
  | "not_found" // 404 on a real resource
  | "not_ready" // 404/405 on an endpoint the backend does not have yet
  | "conflict" // 409: username taken
  | "invalid" // 400/422
  | "locked" // 429/423: too many tries
  | "key_not_set" // 503 {"error":"key not set"}
  | "unavailable" // other 503
  | "server"; // anything else

export class ApiError extends Error {
  constructor(
    readonly kind: ApiErrorKind,
    readonly status: number,
    message: string,
    readonly code: string | null = null,
    readonly body: Record<string, unknown> = {},
    readonly retryAfter: number | null = null,
    readonly messageTa: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
  /** Username suggestions sent back with a 409 username_taken. */
  get suggestions(): string[] {
    const s = this.body.suggestions;
    return Array.isArray(s) ? s.filter((x): x is string => typeof x === "string") : [];
  }
  get attemptsLeft(): number | null {
    const n = this.body.attempts_left;
    return typeof n === "number" ? n : null;
  }
}

function retryAfterSeconds(res: Response, body: Record<string, unknown>): number | null {
  const fromBody = body.retry_after;
  if (typeof fromBody === "number" && fromBody >= 0) return Math.ceil(fromBody);
  const header = res.headers.get("Retry-After");
  if (!header) return null;
  const secs = Number(header);
  if (Number.isFinite(secs)) return Math.max(0, Math.ceil(secs));
  const when = Date.parse(header);
  return Number.isNaN(when) ? null : Math.max(0, Math.ceil((when - Date.now()) / 1000));
}

/** Turns a non-2xx response into an ApiError. Exported for tests. */
export function toApiError(res: Response, body: unknown): ApiError {
  const b: Record<string, unknown> = body && typeof body === "object" ? (body as Record<string, unknown>) : {};
  const code = typeof b.error === "string" ? b.error : null;
  const detail = typeof b.detail === "string" ? b.detail : null;
  const message =
    (typeof b.message === "string" && b.message) || code || detail || res.statusText || `HTTP ${res.status}`;
  const messageTa = typeof b.message_ta === "string" ? b.message_ta : null;
  const s = res.status;
  let kind: ApiErrorKind;
  if (s === 401) kind = "unauthorized";
  else if (s === 403) kind = "forbidden";
  else if (s === 404) kind = !code && detail === "Not Found" ? "not_ready" : "not_found";
  else if (s === 405 || s === 501) kind = "not_ready";
  else if (s === 409) kind = "conflict";
  else if (s === 400 || s === 422) kind = "invalid";
  else if (s === 423 || s === 429) kind = "locked";
  else if (s === 503) kind = /key\s*not\s*set/i.test(code || detail || "") ? "key_not_set" : "unavailable";
  else kind = "server";
  return new ApiError(kind, s, message, code, b, retryAfterSeconds(res, b), messageTa);
}

export async function request<T>(
  path: string,
  init: { method?: string; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: init.method || "GET",
      credentials: "same-origin",
      headers: init.body !== undefined ? { "Content-Type": "application/json", Accept: "application/json" } : { Accept: "application/json" },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      signal: init.signal,
    });
  } catch (err) {
    if ((err as Error)?.name === "AbortError") throw err;
    throw new ApiError("network", 0, "Cannot reach the server");
  }
  const text = await res.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = { detail: text.slice(0, 200) };
    }
  }
  if (!res.ok) throw toApiError(res, body);
  return body as T;
}

const enc = encodeURIComponent;

/** The profile's medium as the book index names it. */
export const bookMedium = (m: Medium): "en" | "ta" => (m === "tamil" ? "ta" : "en");

/** Accepts {profiles:[...]} or a bare list, so a slightly different backend still works. */
export function normaliseProfiles(raw: unknown): ProfilesResponse {
  if (Array.isArray(raw)) return { profiles: raw as ProfileCard[], family_has_parent_pin: raw.length > 0 };
  const r = (raw || {}) as Partial<ProfilesResponse>;
  return { profiles: Array.isArray(r.profiles) ? r.profiles : [], family_has_parent_pin: !!r.family_has_parent_pin };
}

/** {suggestions:[...]} or {username} or a bare list -> clean unique usernames. */
export function normaliseSuggestions(raw: unknown): string[] {
  let list: unknown[] = [];
  if (Array.isArray(raw)) list = raw;
  else if (raw && typeof raw === "object") {
    const r = raw as Record<string, unknown>;
    if (Array.isArray(r.suggestions)) list = r.suggestions;
    else if (typeof r.username === "string") list = [r.username];
  }
  const out: string[] = [];
  for (const x of list) {
    if (typeof x === "string" && x.trim() && !out.includes(x.trim())) out.push(x.trim());
  }
  return out.slice(0, 5);
}

export const api = {
  health: () => request<Health>("/api/features"),
  /** Admin only (the server refuses a student session). */
  setDemoMode: (on: boolean) => request<Health>("/api/admin/demo-mode", { method: "POST", body: { on } }),

  /** GET /api/topics?class=&medium= (signed in; the book medium is "en" or "ta"). */
  topics: (cls?: number, medium?: Medium) => {
    const q = new URLSearchParams();
    if (cls) q.set("class", String(cls));
    if (medium) q.set("medium", bookMedium(medium));
    const qs = q.toString();
    return request<TopicsResponse>(`/api/topics${qs ? `?${qs}` : ""}`);
  },
  /** Boot check: always 200, so a signed-out start logs no 401. */
  session: () => request<{ authenticated: boolean; profile?: Me }>("/api/session"),
  profiles: async () => normaliseProfiles(await request<unknown>("/api/profiles")),
  usernameSuggest: async (name: string) => normaliseSuggestions(await request<unknown>(`/api/username-suggest?name=${enc(name)}`)),
  signup: (body: SignupBody) => request<Me>("/api/profiles", { method: "POST", body }),
  login: (who: { profile_id?: string | number; username?: string }, secret: string) =>
    request<Me>("/api/login", { method: "POST", body: { ...who, secret } }),
  logout: () => request<{ ok: boolean }>("/api/logout", { method: "POST", body: {} }),
  /** A parent on a new device: one child's username plus the parent PIN. Sets the family cookie. */
  parentLogin: (username: string, pin: string) =>
    request<{ ok: boolean; expires_in: number; profile_count: number }>("/api/family/parent-login", {
      method: "POST",
      body: { username, pin },
    }),
  me: () => request<Me>("/api/me"),
  updateMe: (patch: Partial<Me>) => request<Me>("/api/me", { method: "PATCH", body: patch }),
  changeCredential: (current_secret: string, credential_type: CredentialType, secret: string) =>
    request<Me>("/api/me/credential", { method: "POST", body: { current_secret, credential_type, secret } }),
  setParentPin: (pin: string, current_pin?: string) =>
    request<{ ok: boolean }>("/api/family/parent-pin", { method: "POST", body: current_pin ? { pin, current_pin } : { pin } }),
  /** A forgotten password: the parent PIN sets a new one for that student. */
  resetPassword: (username: string, pin: string, credential_type: CredentialType, secret: string) =>
    request<{ ok: boolean }>("/api/family/reset-password", { method: "POST", body: { username, pin, credential_type, secret } }),
  verifyParentPin: (pin: string) => request<{ ok: boolean; expires_in?: number }>("/api/family/verify-pin", { method: "POST", body: { pin } }),
  /** Parent-only (needs the kt_parent cookie from verifyParentPin). Newest first. */
  familyAudit: async (limit = 50) => {
    const r = await request<{ events?: AuditEvent[] }>(`/api/family/audit?limit=${limit}`);
    return Array.isArray(r?.events) ? r.events : [];
  },
  deleteProfile: (id: string | number, parent_pin: string) =>
    request<{ ok: boolean }>(`/api/profiles/${enc(String(id))}`, { method: "DELETE", body: { parent_pin, confirm: true } }),
  parseOnboarding: (step: string, transcript: string, context: Record<string, unknown> = {}) =>
    request<ParseResult>("/api/onboarding/parse", { method: "POST", body: { step, transcript, context } }),
};

// ---- admin (books are admin-managed) ----------------------------------------------------------
// Separate admin identity (kt_admin cookie, Path /api/admin). Admins are created only on the
// server (`python -m app.auth create-admin`). There is deliberately no upload call here: books
// are added by the admin on the server, never by students or parents. /api/admin/books answers
// an empty list with a `note`, and /api/admin/reindex answers 501, until the book pipeline's
// helpers exist.
export type IngestStatus = "queued" | "extracting" | "indexing" | "ingested" | "ready" | "failed" | string;

export interface AdminBook {
  id: string;
  title?: string | null;
  class?: number | null;
  medium?: Medium | null;
  subject?: string | null;
  status?: IngestStatus | null;
  pages?: number | null;
  sections?: number | null;
  chunks?: number | null;
  eval_score?: number | null; // retrieval eval, 0..1
  updated_at?: string | null;
  error?: string | null;
}

export interface AdminMe {
  id: number;
  username: string;
  role: string;
}

export interface AdminUsage {
  used_inr: number;
  budget_inr?: number | null;
  stt_seconds?: number | null;
  tts_chars?: number | null;
  llm_tokens?: number | null;
}

export const adminApi = {
  status: () => request<{ status: string; version: string; demo_mode: boolean; keys: Record<string, boolean> }>("/api/admin/status"),
  setDemoMode: (on: boolean) => request<{ demo_mode: boolean }>("/api/admin/demo-mode", { method: "POST", body: { on } }),
  /** Running Sarvam spend. */
  usage: () => request<AdminUsage>("/api/admin/usage"),
  me: () => request<AdminMe>("/api/admin/me"),
  login: (username: string, password: string) =>
    request<AdminMe>("/api/admin/login", { method: "POST", body: { username, password } }),
  logout: () => request<{ ok: boolean }>("/api/admin/logout", { method: "POST", body: {} }),
  books: async (): Promise<{ books: AdminBook[]; note: string | null }> => {
    const raw = await request<unknown>("/api/admin/books");
    if (Array.isArray(raw)) return { books: raw as AdminBook[], note: null };
    const r = (raw || {}) as { books?: unknown; note?: unknown };
    return { books: Array.isArray(r.books) ? (r.books as AdminBook[]) : [], note: typeof r.note === "string" ? r.note : null };
  },
  reindex: (book_id?: string) =>
    request<{ ok: boolean; status?: IngestStatus }>("/api/admin/reindex", { method: "POST", body: book_id ? { book_id } : {} }),
};
/**
 * The friendly line for an error, for snackbars and inline messages. `en` is the line in the
 * current display language (English, Tamil or Tanglish) and `ta` the Tamil one. Never a code,
 * a protocol name or the server's detail: known codes are worded by lib/errors.ts, and a server
 * message is used only when it is a sentence.
 */
export function describeError(err: unknown): { en: string; ta?: string } {
  const d = getCurrentDisplay();
  const line = (code: string) => ({ en: friendlyError(code, d), ta: friendlyError(code, "ta") });
  if (!(err instanceof ApiError)) return line("generic");
  if (err.kind === "network") return { en: translate(d, "err.network"), ta: translate("ta", "err.network") };
  if (err.kind === "locked" && err.retryAfter) {
    const mins = Math.max(1, Math.ceil(err.retryAfter / 60));
    return {
      en: d === "ta" ? `நிறைய முறை தவறு. ${mins} நிமிடம் கழித்து முயற்சி செய்.` : `Too many tries. Try again in ${mins} minute${mins > 1 ? "s" : ""}.`,
      ta: `நிறைய முறை தவறு. ${mins} நிமிடம் கழித்து முயற்சி செய்.`,
    };
  }
  if (err.code && KNOWN_CODES.includes(err.code)) return line(err.code);
  if (err.kind === "key_not_set") return line("key_not_set");
  if (err.kind === "not_ready") return line("not_ready");
  // A sentence the server wrote for people (e.g. a validation message) is fine; a code is not.
  const msg = (err.message || "").trim();
  if (msg && !looksLikeCode(msg) && !/^HTTP \d+$/.test(msg) && msg.includes(" ")) {
    return { en: d === "ta" && err.messageTa ? err.messageTa : msg, ta: err.messageTa || undefined };
  }
  return line(err.kind);
}