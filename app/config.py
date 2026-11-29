"""Settings read from the environment.

Every key is optional. The app has to start and show its main screen with no .env and no keys,
so nothing in here may raise when a variable is missing. Key values are never printed: the
key fields are hidden from repr() and only their presence (a bool) leaves this module.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

ROOT = Path(__file__).resolve().parent.parent

_TRUE = {"1", "true", "on", "yes"}
_FALSE = {"0", "false", "off", "no"}


def _clean(value: Optional[str]) -> Optional[str]:
    value = (value or "").strip()
    return value or None


def _demo_setting(value: Optional[str]) -> str:
    """Normalise DEMO_MODE to 'on', 'off' or 'auto' (anything unrecognised means auto)."""
    value = (value or "").strip().lower()
    if value in _TRUE:
        return "on"
    if value in _FALSE:
        return "off"
    return "auto"


def _port(value: Optional[str], default: int = 8000) -> int:
    try:
        port = int((value or "").strip())
    except ValueError:
        return default
    return port if 0 < port < 65536 else default


def _ms(value: Optional[str], default: int) -> int:
    try:
        ms = int((value or "").strip())
    except ValueError:
        return default
    return ms if 0 < ms <= 5000 else default


def _count(value: Optional[str], default: int) -> int:
    try:
        n = int((value or "").strip())
    except ValueError:
        return default
    return n if n >= 0 else default


def _budget(value: Optional[str], default: float) -> float:
    try:
        amount = float((value or "").strip())
    except ValueError:
        return default
    return amount if amount >= 0 else default


@dataclass(frozen=True)
class Settings:
    # Secrets. repr=False keeps them out of logs and tracebacks.
    sarvam_api_key: Optional[str] = field(default=None, repr=False)
    gemini_api_key: Optional[str] = field(default=None, repr=False)

    sarvam_base_url: str = "https://api.sarvam.ai"
    stt_model: str = "saaras:v4"
    stt_mode: str = "codemix"
    # Live-measured 28 Nov 2026 on a Tanglish clip: fast + 400 ms silence + 100 ms min speech cut the
    # first partial from 1.4 s to 0.8 s and the final from 1.6 s to 1.0 s with identical transcripts.
    stt_stream_type: str = "fast"
    stt_silence_ms: int = 400
    stt_min_speech_ms: int = 100
    language_code: str = "ta-IN"
    # One voice for every spoken line: greeting, fixed lines, lessons, stories and replies.
    tts_model: str = "bulbul:v3"
    tts_speaker: str = "ishita"
    llm_model: str = "sarvam-105b-conversations"
    gemini_model: str = ""

    demo_mode: str = "auto"
    sarvam_budget_inr: float = 80.0  # soft cap on estimated Sarvam spend, in rupees
    daily_ai_calls: int = 150  # AI answers one student may ask for in a day
    daily_anon_ai_calls: int = 200  # spoken sign-up answers parsed in a day, for everyone
    daily_stt_seconds: int = 1800  # speech one student may send to transcription in a day
    daily_anon_stt_seconds: int = 600  # speech before sign-in (spoken sign-up), for everyone
    # Gemini path only (app/provider.py): characters one student may have read aloud in a day,
    # and the whole deployment's daily totals for listening, reading aloud and text model calls.
    daily_tts_chars: int = 60000
    deployment_daily_speech_seconds: int = 36000
    deployment_daily_tts_chars: int = 600000
    deployment_daily_ai_calls: int = 1500
    port: int = 8000
    log_dir: Path = ROOT / "logs"
    data_dir: Path = ROOT / "data"
    # SQLite file for family profiles and sessions. Default: <data_dir>/state/app.db (git-ignored).
    db_path: Optional[Path] = None

    @property
    def db_file(self) -> Path:
        return Path(self.db_path) if self.db_path else Path(self.data_dir) / "state" / "app.db"

    @property
    def keys(self) -> dict[str, bool]:
        """Which keys are present. Presence only, never the value."""
        return {
            "sarvam": self.sarvam_api_key is not None,
            "gemini": self.gemini_api_key is not None,
        }

    def effective_demo(self, override: Optional[bool] = None, provider: str = "sarvam") -> bool:
        """Demo mode replays recorded audio and fixtures instead of calling a provider.

        A runtime override (the switch on the main screen) wins. Otherwise DEMO_MODE=on or off
        decides, and 'auto' means demo whenever the provider in use (app/provider.py) has no key.
        """
        if override is not None:
            return override
        if self.demo_mode == "on":
            return True
        if self.demo_mode == "off":
            return False
        return not self.keys[provider]


def load_settings(
    env: Optional[Mapping[str, str]] = None, *, load_dotenv_file: bool = False
) -> Settings:
    """Build Settings from `env` (default: os.environ).

    With load_dotenv_file=True a .env next to the app is read first, without overriding
    variables that are already set. A missing .env is fine.
    """
    if load_dotenv_file and env is None:
        try:
            from dotenv import load_dotenv

            load_dotenv(ROOT / ".env", override=False)
        except ImportError:  # python-dotenv is optional at runtime
            pass
    source = os.environ if env is None else env
    get = source.get
    defaults = Settings()
    return Settings(
        sarvam_api_key=_clean(get("SARVAM_API_KEY")),
        gemini_api_key=_clean(get("GEMINI_API_KEY")),
        sarvam_base_url=_clean(get("SARVAM_BASE_URL")) or defaults.sarvam_base_url,
        stt_model=_clean(get("STT_MODEL")) or defaults.stt_model,
        stt_mode=_clean(get("STT_MODE")) or defaults.stt_mode,
        stt_stream_type=_clean(get("STT_STREAM_TYPE")) or defaults.stt_stream_type,
        stt_silence_ms=_ms(get("STT_SILENCE_DURATION_MS"), defaults.stt_silence_ms),
        stt_min_speech_ms=_ms(get("STT_MIN_SPEECH_DURATION_MS"), defaults.stt_min_speech_ms),
        language_code=_clean(get("LANGUAGE_CODE")) or defaults.language_code,
        tts_model=_clean(get("TTS_MODEL")) or defaults.tts_model,
        tts_speaker=_clean(get("TTS_SPEAKER")) or defaults.tts_speaker,
        llm_model=_clean(get("LLM_MODEL")) or defaults.llm_model,
        gemini_model=_clean(get("GEMINI_MODEL")) or defaults.gemini_model,
        demo_mode=_demo_setting(get("DEMO_MODE")),
        sarvam_budget_inr=_budget(get("SARVAM_BUDGET_INR"), defaults.sarvam_budget_inr),
        daily_ai_calls=_count(get("KT_DAILY_AI_CALLS"), defaults.daily_ai_calls),
        daily_anon_ai_calls=_count(get("KT_DAILY_ANON_AI_CALLS"), defaults.daily_anon_ai_calls),
        daily_stt_seconds=_count(get("KT_DAILY_STT_SECONDS"), defaults.daily_stt_seconds),
        daily_anon_stt_seconds=_count(get("KT_DAILY_ANON_STT_SECONDS"), defaults.daily_anon_stt_seconds),
        daily_tts_chars=_count(get("KT_DAILY_TTS_CHARS"), defaults.daily_tts_chars),
        deployment_daily_speech_seconds=_count(get("KT_DEPLOYMENT_DAILY_SPEECH_SECONDS"),
                                               defaults.deployment_daily_speech_seconds),
        deployment_daily_tts_chars=_count(get("KT_DEPLOYMENT_DAILY_TTS_CHARS"),
                                          defaults.deployment_daily_tts_chars),
        deployment_daily_ai_calls=_count(get("KT_DEPLOYMENT_DAILY_AI_CALLS"),
                                         defaults.deployment_daily_ai_calls),
        port=_port(get("PORT")),
        log_dir=Path(_clean(get("LOG_DIR")) or defaults.log_dir),
        data_dir=Path(_clean(get("DATA_DIR")) or defaults.data_dir),
        db_path=Path(p) if (p := _clean(get("DB_PATH"))) else None,
    )
