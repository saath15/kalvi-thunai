// Every error code the server can send (socket errors, REST errors, notices), mapped to one
// friendly line in the display language. The page never shows a code, a protocol name or the
// server's detail text; an unknown code gets the generic line.
import type { StringKey } from "@/i18n/en";
import { getCurrentDisplay, translate, type Display } from "@/i18n";

export type ErrorAction = "sign_in" | "retry" | "type_instead";

const GROUPS: [StringKey, ErrorAction | null, string[]][] = [
  ["err.voice_resting", "type_instead", ["key_not_set", "budget_exhausted", "voice_resting", "stt_unavailable", "tts_unavailable", "llm_unavailable", "ai_unavailable", "invalid_subscription_key", "invalid_request", "inactivity_timeout", "voice_credit_out", "stt", "tts"]],
  ["err.daily_limit", "type_instead", ["daily_limit"]],
  ["err.connection", "retry", ["heartbeat_lost", "bad_origin", "network", "connection_lost"]],
  ["err.replaced", null, ["replaced"]],
  ["err.sign_in", "sign_in", ["sign_in_required", "not_signed_in", "sign_up_first", "admin_not_signed_in", "unauthorized"]],
  ["err.rate_limited", null, ["rate_limited", "too_many_families", "locked"]],
  ["err.wrong_secret", null, ["wrong_secret"]],
  ["err.parent_pin", null, ["wrong_parent_pin", "parent_pin_required", "no_parent_pin"]],
  ["err.parent_pin_exists", null, ["parent_pin_exists"]],
  ["err.username_taken", null, ["username_taken"]],
  ["err.confirm", null, ["consent_required", "confirm_required", "adult_confirmation_required"]],
  ["err.class_not_allowed", null, ["class_not_allowed"]],
  ["err.board", null, ["board_coming_soon"]],
  ["err.not_found", null, ["not_found", "no_exercise", "no_figure", "no_explanation", "no_profile"]],
  ["err.not_available", null, ["not_available", "not_ready"]],
  ["err.typed_only", null, ["typed_only"]],
  ["err.generic", "retry", ["bad_json", "unknown_type", "invalid", "bad_choice", "bad_question", "bad_subject", "bad_phrase_values", "unknown_phrase", "empty_text", "not_tamil_script", "too_long", "one_sentence_per_call", "bad_cites", "invalid_model", "wrong_language", "reindex_failed", "server", "unavailable", "forbidden", "conflict"]],
];

const BY_CODE = new Map<string, { key: StringKey; action: ErrorAction | null }>();
for (const [key, action, codes] of GROUPS) for (const c of codes) BY_CODE.set(c, { key, action });

/** Notices that are information for the app, never a line on screen. */
export const SILENT_CODES = new Set(["gemini_test_voice", "backup_voice"]);

/** Every code this file knows (tests check none of them reaches the page). */
export const KNOWN_CODES = [...BY_CODE.keys(), ...SILENT_CODES];

/** A code-shaped value: snake_case or a provider "http_503". */
export const looksLikeCode = (s: string) => /^[a-z]+(_[a-z0-9]+)+$|^[a-z]+$/.test(s.trim()) && !/\s/.test(s.trim());

export function errorInfo(code: string | null | undefined): { key: StringKey; action: ErrorAction | null } {
  const c = String(code ?? "").trim();
  if (/^http_\d+$/.test(c)) return BY_CODE.get("tts_unavailable")!;
  return BY_CODE.get(c) ?? { key: "err.generic", action: "retry" };
}

/** The friendly line for a code, in the given (or current) display language. */
export function friendlyError(code: string | null | undefined, d: Display = getCurrentDisplay()): string {
  return translate(d, errorInfo(code).key);
}
