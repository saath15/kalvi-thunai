"""What the browser may be told when a voice provider fails: never the provider's own words.

Every outgoing socket message passes through `public_message`. A provider status or error text
(for example a quota or billing reply) is logged on the server and replaced by one calm code.
"""

from __future__ import annotations

import logging

log = logging.getLogger("kt.provider")

# Codes the app itself raises, with its own wording. Anything else came from a provider.
OWN_CODES = frozenset({"key_not_set", "budget_exhausted", "daily_limit", "voice_resting", "stt_unavailable",
                       "tts_unavailable", "unknown_phrase", "bad_phrase_values", "empty_text", "not_tamil_script",
                       "one_sentence_per_call", "too_long"})


def public_message(payload: dict) -> dict:
    kind = payload.get("type")
    if kind == "stt.reconnecting":
        return {"type": kind}
    if kind == "error" and payload.get("feature") not in ("tts", "stt", "llm"):
        # a protocol or state error: the page words it itself from the code, never from our text
        return {k: v for k, v in payload.items() if k != "detail"}
    if kind != "error":
        return payload
    code = str(payload.get("code", ""))
    if code in OWN_CODES:
        return {k: v for k, v in payload.items() if k != "detail"}
    log.warning("%s provider error %s: %s", payload.get("feature"), code[:60], str(payload.get("detail", ""))[:200])
    clean = {k: payload[k] for k in ("type", "feature", "fatal", "id") if k in payload}
    return {**clean, "code": "voice_resting"}
