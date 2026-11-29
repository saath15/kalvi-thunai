"""Sarvam spend meter with a soft cap.

Every Sarvam call (speech to text seconds, text to speech characters, LLM tokens) is logged to
logs/usage.jsonl with an estimated rupee cost. Totals are rebuilt from that file at start, so
the running total survives restarts. Past the soft cap (SARVAM_BUDGET_INR, default 80) the app
stops spending: speech falls back to cached audio, the LLM falls back to Gemini, and the UI
shows a small notice. Other providers (for example Gemini) are logged with cost 0 so the log
still shows where calls went.

Prices (docs.sarvam.ai, checked 28 Nov 2026): STT 0.49 rupees per minute, Bulbul v4 flash TTS
2 rupees per 1,000 characters, sarvam-105b 10 rupees per million input tokens and 25 per
million output tokens. Estimates only: the dashboard is the source of truth for the balance.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

STT_INR_PER_MIN = 0.49
TTS_INR_PER_1K_CHARS = 2.0
LLM_INR_PER_M_IN = 10.0
LLM_INR_PER_M_OUT = 25.0
DEFAULT_BUDGET_INR = 80.0
SARVAM = "sarvam"


def cost_stt(seconds: float) -> float:
    return max(0.0, seconds) / 60.0 * STT_INR_PER_MIN


def cost_tts(chars: int) -> float:
    return max(0, chars) / 1000.0 * TTS_INR_PER_1K_CHARS


def cost_llm(tokens_in: int, tokens_out: int) -> float:
    return max(0, tokens_in) / 1e6 * LLM_INR_PER_M_IN + max(0, tokens_out) / 1e6 * LLM_INR_PER_M_OUT


class UsageMeter:
    def __init__(self, log_dir: Optional[Path] = None, budget_inr: float = DEFAULT_BUDGET_INR,
                 persist: Optional[bool] = None) -> None:
        # KT_NO_USAGE_LOG=1 (set by the test suite) keeps offline runs out of the real log;
        # persist=True overrides it for the few live tests that really spend credit.
        if persist is None:
            persist = os.environ.get("KT_NO_USAGE_LOG") != "1"
        self.path: Optional[Path] = Path(log_dir) / "usage.jsonl" if (log_dir and persist) else None
        self.budget_inr = float(budget_inr)
        self._lock = threading.Lock()
        self._sarvam = {"inr": 0.0, "stt_seconds": 0.0, "tts_chars": 0,
                        "llm_tokens_in": 0, "llm_tokens_out": 0, "calls": 0}
        self._other_llm_tokens = 0
        self._load()

    # ---- recording ------------------------------------------------------------------------
    def record_stt(self, seconds: float, *, provider: str = SARVAM) -> float:
        cost = cost_stt(seconds) if provider == SARVAM else 0.0
        self._add({"kind": "stt", "provider": provider, "seconds": round(float(seconds), 2)}, cost)
        return cost

    def record_tts(self, chars: int, *, provider: str = SARVAM, per_1k: Optional[float] = None) -> float:
        cost = (cost_tts(chars) if per_1k is None else max(0, chars) / 1000.0 * per_1k) if provider == SARVAM else 0.0
        self._add({"kind": "tts", "provider": provider, "chars": int(chars)}, cost)
        return cost

    def record_llm(self, tokens_in: int, tokens_out: int, *, provider: str = SARVAM, model: str = "") -> float:
        cost = cost_llm(tokens_in, tokens_out) if provider == SARVAM else 0.0
        self._add({"kind": "llm", "provider": provider, "model": model,
                   "tokens_in": int(tokens_in), "tokens_out": int(tokens_out)}, cost)
        return cost

    def _add(self, record: dict[str, Any], cost: float) -> None:
        record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), **record,
                  "cost_inr": round(cost, 4)}
        with self._lock:
            self._apply(record)
            if self.path is not None:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    with self.path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                except OSError:
                    pass  # metering must never break a lesson

    def _apply(self, rec: dict[str, Any]) -> None:
        if rec.get("provider") != SARVAM:
            if rec.get("kind") == "llm":
                self._other_llm_tokens += int(rec.get("tokens_in", 0)) + int(rec.get("tokens_out", 0))
            return
        s = self._sarvam
        s["inr"] += float(rec.get("cost_inr", 0.0))
        s["calls"] += 1
        s["stt_seconds"] += float(rec.get("seconds", 0.0))
        s["tts_chars"] += int(rec.get("chars", 0))
        s["llm_tokens_in"] += int(rec.get("tokens_in", 0)) if rec.get("kind") == "llm" else 0
        s["llm_tokens_out"] += int(rec.get("tokens_out", 0)) if rec.get("kind") == "llm" else 0

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(rec, dict):
                    self._apply(rec)
        except OSError:
            pass

    # ---- reading --------------------------------------------------------------------------
    @property
    def used_inr(self) -> float:
        with self._lock:
            return self._sarvam["inr"]

    @property
    def over_budget(self) -> bool:
        return self.used_inr >= self.budget_inr

    def totals(self) -> dict[str, Any]:
        with self._lock:
            s = dict(self._sarvam)
            other = self._other_llm_tokens
        used = round(s["inr"], 4)
        return {
            "used_inr": used,
            "budget_inr": self.budget_inr,
            "remaining_inr": round(max(0.0, self.budget_inr - used), 4),
            "over_budget": used >= self.budget_inr,
            "stt_seconds": round(s["stt_seconds"], 2),
            "tts_chars": s["tts_chars"],
            "llm_tokens": s["llm_tokens_in"] + s["llm_tokens_out"],
            "llm_tokens_in": s["llm_tokens_in"],
            "llm_tokens_out": s["llm_tokens_out"],
            "sarvam_calls": s["calls"],
            "other_provider_llm_tokens": other,
            "note": "Estimates from published prices; the provider's dashboard is the source of truth.",
        }


_default = UsageMeter()


def configure(log_dir: Optional[Path], budget_inr: float = DEFAULT_BUDGET_INR) -> UsageMeter:
    """Replace the process-wide meter (called once at app start)."""
    global _default
    _default = UsageMeter(log_dir, budget_inr)
    return _default


def get_meter() -> UsageMeter:
    return _default


def admin_router():
    """GET /api/admin/usage for the admin Library screen (admin session required)."""
    from fastapi import APIRouter, Depends

    from .auth.context import get_current_admin

    router = APIRouter()

    @router.get("/api/admin/usage")
    def usage(_admin=Depends(get_current_admin)) -> dict:
        return get_meter().totals()

    return router
