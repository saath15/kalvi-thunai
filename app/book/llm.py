"""Small LLM client: Sarvam chat completions, every result cached on disk.

Gemini is used by the offline book build (textbook text only; allow_gemini_for_book_build()) and,
in a running server, only for requests that passed the gate in app/provider.py: adult evaluators
behind the 18+ gate, or the owner testing on this computer. Google's API terms bar services for
under-18s (and require the paid tier for users in the UK or EEA), so it is never a student path.

Sarvam: POST {base}/v1/chat/completions, header api-subscription-key, OpenAI-compatible body
(model sarvam-105b-conversations, response_format json_object for JSON). Gemini: REST
generateContent with header x-goog-api-key; on a running server the lite models come first, one
try per model and no sleeping (someone is waiting), a model that used up its daily free quota is
skipped until the next day. Key values are read through keys.get_key and never
logged. The cache key is a hash of (provider, model, messages, options), so re-running a build
does not spend credit twice.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Optional

import httpx

from ..config import ROOT
from ..provider import gemini_active
from .keys import get_key

SARVAM_BASE = os.environ.get("SARVAM_BASE_URL", "https://api.sarvam.ai").rstrip("/")
SARVAM_MODEL = os.environ.get("LLM_MODEL", "sarvam-105b-conversations")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash"
# Free-tier keys allow ~20 requests per model per day: rotate through these when one is used up.
GEMINI_MODELS = [m.strip() for m in (os.environ.get("KT_GEMINI_MODELS") or ",".join([
    GEMINI_MODEL, "gemini-3.6-flash", "gemini-3.7-flash", "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-flash-latest"])).split(",") if m.strip()]
_exhausted: dict[str, str] = {}  # model -> UTC date it hit its daily cap
_http_client: Optional[httpx.Client] = None


def http() -> httpx.Client:
    """One kept-alive connection pool for Sarvam: no new TLS handshake on every turn."""
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.Client(limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=120))
    return _http_client


def prewarm() -> None:
    """Open the connection before the first question (costs nothing)."""
    if gemini_active():
        return  # nothing of this request goes to the other provider, not even a connection
    try:
        http().get(f"{SARVAM_BASE}/", timeout=5)
    except Exception:  # noqa: BLE001 - only an optimisation
        pass
_book_build = False  # True only in the offline book command line


def allow_gemini_for_book_build() -> None:
    global _book_build
    _book_build = True


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _exhausted_file() -> Path:
    return CACHE_DIR.parent / "gemini_exhausted.json"


def _load_exhausted() -> None:
    try:
        data = json.loads(_exhausted_file().read_text(encoding="utf-8"))
        _exhausted.update({m: d for m, d in data.items() if d == _today()})
    except (OSError, json.JSONDecodeError):
        pass


def _mark_exhausted(model: str) -> None:
    _exhausted[model] = _today()
    try:
        _exhausted_file().parent.mkdir(parents=True, exist_ok=True)
        _exhausted_file().write_text(json.dumps(_exhausted), encoding="utf-8")
    except OSError:
        pass


# A running server (the Gemini path behind app/provider.py) answers a student who is waiting:
# the lite models first (0.9-1.3 s for a lesson's typed JSON, measured 28 Nov 2026, and a larger
# free daily quota), one attempt per model, no sleeping between tries. KT_GEMINI_SERVE_MODELS
# overrides the order.
GEMINI_SERVE_MODELS = [m.strip() for m in (os.environ.get("KT_GEMINI_SERVE_MODELS") or ",".join([
    "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", GEMINI_MODEL, "gemini-3.6-flash", "gemini-3.7-flash",
    "gemini-3.8-flash", "gemini-flash-lite-latest", "gemini-flash-latest"])).split(",") if m.strip()]
GEMINI_SERVE_TIMEOUT_S = 6.0  # one model that hangs must not hold the lesson: the next one is tried


def _serving() -> bool:
    return gemini_active() and not _book_build


# Set by the app (app/main.py): counts one Gemini text call against the deployment's daily total
# (KT_DEPLOYMENT_DAILY_AI_CALLS). False means today's total is used up.
_serve_cap: Optional[Callable[[], bool]] = None


def set_serve_cap(fn: Optional[Callable[[], bool]]) -> None:
    global _serve_cap
    _serve_cap = fn


def _charge_serving() -> None:
    if _serving() and _serve_cap is not None and not _serve_cap():
        raise LLMUnavailable("deployment daily cap reached")


def gemini_models() -> list[str]:
    _load_exhausted()
    models = GEMINI_SERVE_MODELS if _serving() else GEMINI_MODELS
    return [m for m in models if _exhausted.get(m) != _today()]


def _thinking(model: str) -> str:
    return "minimal" if "lite" in model else GEMINI_THINKING


def _quota_hit(model: str, status: int, text: str) -> None:
    if status == 429 and "PerDay" in text:
        _mark_exhausted(model)
        raise LLMUnavailable(f"gemini {model} daily quota used up")
GEMINI_THINKING = os.environ.get("KT_GEMINI_THINKING", "low")
CACHE_DIR = Path(os.environ.get("KT_LLM_CACHE", ROOT / "data" / "cache" / "llm"))


class LLMUnavailable(RuntimeError):
    """No provider key, or every provider failed."""


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    cached: bool
    seconds: float
    tokens_in: int = 0
    tokens_out: int = 0
    cost_inr: float = 0.0


def _cache_path(provider: str, model: str, messages: list, opts: dict) -> Path:
    blob = json.dumps([provider, model, messages, opts], ensure_ascii=False, sort_keys=True)
    return CACHE_DIR / f"{hashlib.sha256(blob.encode('utf-8')).hexdigest()[:32]}.json"


def _read_cache(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _write_cache(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")


def _sarvam_body(messages: list, *, json_mode: bool, max_tokens: int, temperature: float,
                 stream: bool, model: str = "") -> dict:
    model = model or SARVAM_MODEL
    if model == "sarvam-105b-conversations":
        max_tokens = min(max_tokens, 8192)  # the API rejects larger output budgets for this model
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": stream,
    }
    if model == "sarvam-105b":
        body["reasoning_effort"] = None  # reasoning off: its tokens bill as output
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    return body


def _gemini_payload(messages: list, *, json_mode: bool, max_tokens: int, temperature: float) -> dict:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in messages
        if m["role"] != "system"
    ]
    cfg: dict = {"maxOutputTokens": max_tokens, "temperature": temperature,
                 "thinkingConfig": {"thinkingLevel": GEMINI_THINKING}}
    if json_mode:
        cfg["responseMimeType"] = "application/json"
    payload: dict = {"contents": contents, "generationConfig": cfg}
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    return payload


def _rough_tokens(text: str) -> int:
    return max(1, len(text) // 3)


def _meter():
    from .. import usage

    return usage.get_meter()


def _record(provider: str, model: str, messages: list, text: str, usage_fields: Optional[dict]) -> None:
    """Log every provider call to the usage meter (Gemini is logged at cost 0)."""
    u = usage_fields or {}
    tin = u.get("in") or _rough_tokens("".join(m.get("content", "") for m in messages))
    tout = u.get("out") or _rough_tokens(text)
    try:
        _meter().record_llm(int(tin), int(tout), provider=provider, model=model)
    except Exception:  # metering must never break a lesson or a build
        pass


def sarvam_allowed() -> bool:
    try:
        return not _meter().over_budget
    except Exception:
        return True


def _call_sarvam(messages, key, *, json_mode, max_tokens, temperature, timeout,
                 model: str = "") -> tuple[str, dict]:
    model = model or SARVAM_MODEL
    res = http().post(
        f"{SARVAM_BASE}/v1/chat/completions",
        headers={"api-subscription-key": key, "Content-Type": "application/json"},
        json=_sarvam_body(messages, json_mode=json_mode, max_tokens=max_tokens,
                          temperature=temperature, stream=False, model=model),
        timeout=timeout,
    )
    if res.status_code != 200:
        raise LLMUnavailable(f"sarvam HTTP {res.status_code}: {res.text[:300]}")
    body = res.json()
    msg = body["choices"][0]["message"]
    text = msg.get("content") or ""
    u = body.get("usage") or {}
    usage_fields = {"in": u.get("prompt_tokens"), "out": u.get("completion_tokens")}
    _record("sarvam", model, messages, text, usage_fields)
    if not text.strip():
        raise LLMUnavailable("sarvam returned empty content")
    if body["choices"][0].get("finish_reason") == "length":
        raise LLMUnavailable("sarvam finish_reason length")
    return text, usage_fields


def _call_gemini(messages, key, *, json_mode, max_tokens, temperature, timeout,
                 model: str = "") -> tuple[str, dict]:
    model = model or GEMINI_MODEL
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = _gemini_payload(messages, json_mode=json_mode, max_tokens=max_tokens,
                              temperature=temperature)
    payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": _thinking(model)}
    if _serving():
        timeout = min(timeout, GEMINI_SERVE_TIMEOUT_S)
    res = httpx.post(url, headers={"x-goog-api-key": key}, json=payload, timeout=timeout)
    _quota_hit(model, res.status_code, res.text)
    if res.status_code != 200:
        raise LLMUnavailable(f"gemini HTTP {res.status_code}: {res.text[:300]}")
    body = res.json()
    cand = body["candidates"][0]
    parts = cand.get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    um = body.get("usageMetadata") or {}
    usage_fields = {"in": um.get("promptTokenCount"), "out": um.get("candidatesTokenCount")}
    _record("gemini", model, messages, text, usage_fields)
    if cand.get("finishReason") not in (None, "STOP"):
        raise LLMUnavailable(f"gemini finishReason {cand.get('finishReason')}")
    return text, usage_fields


def _sarvam_variant(model: Optional[str]) -> str:
    """"sarvam:sarvam-105b" picks a Sarvam model; plain "sarvam" or None uses LLM_MODEL."""
    if model and model.startswith("sarvam:"):
        return model.split(":", 1)[1]
    return SARVAM_MODEL


def providers(model: Optional[str] = None) -> list[tuple[str, str, str]]:
    """(provider, model, key) in preference order.

    In a running server: Gemini only, for a request that passed the gate in app/provider.py;
    otherwise Sarvam only, and nothing once the soft budget cap is reached.
    In the offline book build: model="gemini" is Gemini only; otherwise Sarvam, then Gemini.
    """
    g = get_key("GEMINI_API_KEY")
    if g and gemini_active() and not _book_build:
        return [("gemini", m, g) for m in gemini_models()]
    s = get_key("SARVAM_API_KEY")
    out = []
    if s and model != "gemini" and sarvam_allowed():
        out.append(("sarvam", _sarvam_variant(model), s))
    if g and _book_build:
        out.extend(("gemini", m, g) for m in gemini_models())
    return out


def complete(messages: list, *, json_mode: bool = False, max_tokens: int = 2048,
             temperature: float = 0.2, timeout: float = 120.0, use_cache: bool = True,
             model: Optional[str] = None, prefer: Optional[str] = None) -> LLMResult:
    """One completion, cached on disk.

    model: "gemini" (bulk builds), "sarvam" (demo packs, Tamil wording), or None (auto).
    `prefer` is the older name for the same choice.
    """
    model = model or prefer
    opts = {"json": json_mode, "max_tokens": max_tokens, "temperature": temperature}
    order = [("sarvam", _sarvam_variant(model))]
    if _serving():  # a Sarvam model name means nothing here
        order, model = [("gemini", m) for m in dict.fromkeys(GEMINI_SERVE_MODELS + GEMINI_MODELS)], None
    if _book_build:
        order += [("gemini", m) for m in GEMINI_MODELS]
    if model == "gemini":
        order = order[1:]  # an explicit choice only reuses that provider's cached answers
    elif model and model.startswith("sarvam"):
        order = order[:1]
    if use_cache:  # a cached answer costs nothing: look before needing a key
        for provider, m in order:
            hit = _read_cache(_cache_path(provider, m, messages, opts))
            if hit:
                return LLMResult(hit["text"], provider, m, True, 0.0)
    avail = providers(model)
    if not avail:
        raise LLMUnavailable("no usable LLM key (SARVAM_API_KEY unset or the budget is used up)")
    errors = []
    # Serving: the whole answer has a deadline, so a run of busy models cannot hold a lesson.
    deadline = time.monotonic() + max(timeout, 2 * GEMINI_SERVE_TIMEOUT_S) if _serving() else None
    for provider, m, key in avail:
        if deadline is not None and deadline - time.monotonic() < 1.0:
            errors.append("gemini: out of time")
            break
        if provider == "sarvam":
            def call(*a, _m=m, **kw):
                return _call_sarvam(*a, model=_m, **kw)
        else:
            def call(*a, _m=m, **kw):
                return _call_gemini(*a, model=_m, **kw)
        attempts = 2 if provider == "sarvam" else 1 if _serving() else 4
        for attempt in range(attempts):
            if provider == "sarvam" and not sarvam_allowed():
                errors.append("sarvam: budget cap reached")
                break
            t0 = time.perf_counter()
            try:
                if provider == "gemini":
                    _charge_serving()
                left = timeout if deadline is None else max(1.0, min(timeout, deadline - time.monotonic()))
                text, _u = call(messages, key, json_mode=json_mode, max_tokens=max_tokens,
                                temperature=temperature, timeout=left)
            except (LLMUnavailable, httpx.HTTPError, KeyError, IndexError) as exc:
                msg = str(exc)
                errors.append(f"{provider}/{m}: {msg[:200]}")
                if "deployment daily cap" in msg:
                    raise LLMUnavailable(msg) from None  # no model may answer today
                if "daily quota" in msg or (provider == "gemini" and _serving()):
                    break  # someone is waiting: the next model now, no sleeping
                if any(s in msg for s in ("429", "503", "500", "timed out", "finishReason")):
                    time.sleep(min(60, 6 * (attempt + 1)))
                continue
            dt = time.perf_counter() - t0
            if use_cache:
                _write_cache(_cache_path(provider, m, messages, opts),
                             {"provider": provider, "model": m, "text": text,
                              "seconds": round(dt, 3), "ts": time.time()})
            tin = int(_u.get("in") or _rough_tokens("".join(x.get("content", "") for x in messages)))
            tout = int(_u.get("out") or _rough_tokens(text))
            from .. import usage as _usage

            cost = _usage.cost_llm(tin, tout) if provider == "sarvam" else 0.0
            return LLMResult(text, provider, m, False, dt, tin, tout, cost)
    raise LLMUnavailable("; ".join(errors))


def stream(messages: list, *, max_tokens: int = 400, temperature: float = 0.2,
           timeout: float = 30.0, model: Optional[str] = None) -> Iterator[tuple[str, str]]:
    """Yield (provider, text_delta) pieces from Sarvam's stream (unless over budget).

    Raises LLMUnavailable before the first yield if nothing can answer.
    """
    avail = providers(model)
    if not avail:
        raise LLMUnavailable("no usable LLM key")
    errors = []
    for provider, m, key in avail:
        pieces: list[str] = []
        try:
            if provider == "gemini":
                _charge_serving()
            if provider == "sarvam":
                gen = _stream_sarvam(messages, key, max_tokens, temperature, timeout)
            else:  # serving: a model that does not answer within the cap gives way to the next
                wait = min(timeout, GEMINI_SERVE_TIMEOUT_S) if _serving() else timeout
                gen = _stream_gemini(messages, key, max_tokens, temperature, wait, m)
            first = next(gen, None)
            if first is None:
                errors.append(f"{provider}: empty stream")
                continue
            pieces.append(first)
            yield provider, first
            for piece in gen:
                pieces.append(piece)
                yield provider, piece
            _record(provider, m, messages, "".join(pieces), None)
            return
        except (LLMUnavailable, httpx.HTTPError) as exc:
            if pieces:
                _record(provider, m, messages, "".join(pieces), None)
                raise
            errors.append(f"{provider}: {str(exc)[:200]}")
    raise LLMUnavailable("; ".join(errors))


def _stream_sarvam(messages, key, max_tokens, temperature, timeout) -> Iterator[str]:
    body = _sarvam_body(messages, json_mode=False, max_tokens=max_tokens,
                        temperature=temperature, stream=True)
    with http().stream("POST", f"{SARVAM_BASE}/v1/chat/completions",
                      headers={"api-subscription-key": key}, json=body, timeout=timeout) as res:
        if res.status_code != 200:
            res.read()
            raise LLMUnavailable(f"sarvam HTTP {res.status_code}: {res.text[:200]}")
        for line in res.iter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            try:
                delta = json.loads(data)["choices"][0].get("delta", {}).get("content")
            except (json.JSONDecodeError, KeyError, IndexError):
                continue
            if delta:
                yield delta


def _stream_gemini(messages, key, max_tokens, temperature, timeout, model="") -> Iterator[str]:
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/{model or GEMINI_MODEL}"
           ":streamGenerateContent?alt=sse")
    payload = _gemini_payload(messages, json_mode=False, max_tokens=max_tokens,
                              temperature=temperature)
    payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": _thinking(model or GEMINI_MODEL)}
    with httpx.stream("POST", url, headers={"x-goog-api-key": key}, json=payload,
                      timeout=timeout) as res:
        if res.status_code != 200:
            res.read()
            _quota_hit(model or GEMINI_MODEL, res.status_code, res.text)
            raise LLMUnavailable(f"gemini HTTP {res.status_code}: {res.text[:200]}")
        for line in res.iter_lines():
            if not line.startswith("data:"):
                continue
            try:
                parts = json.loads(line[5:])["candidates"][0]["content"]["parts"]
            except (json.JSONDecodeError, KeyError, IndexError):
                continue
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            if text:
                yield text


def parse_json(text: str):
    """Parse a JSON reply, tolerating ```json fences or leading prose."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t[3:]
        t = t.rsplit("```", 1)[0]
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start = min([i for i in (t.find("{"), t.find("[")) if i >= 0], default=-1)
        end = max(t.rfind("}"), t.rfind("]"))
        if start >= 0 and end > start:
            return json.loads(t[start:end + 1])
        raise
