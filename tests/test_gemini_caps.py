"""Daily caps on the Gemini path: per student (reading aloud, speech) and for the whole deployment
(listening, reading aloud, text calls). A spent deployment shows only "voice_resting"."""

import contextvars
from types import SimpleNamespace as NS

import pytest

from app import provider
from app.book import llm
from app.config import load_settings
from app.security import limits
from app.security.wsguard import PCM_BYTES_PER_S, STT_CHARGE_S, SocketGuard


def settings(tmp_path, **env):
    base = {"DB_PATH": str(tmp_path / "app.db"), "LOG_DIR": str(tmp_path / "logs"), "DATA_DIR": str(tmp_path)}
    return load_settings({**base, **env})


def gated(fn):
    def inner():
        provider.use_gemini(True)
        return fn()
    return contextvars.copy_context().run(inner)


def test_reading_aloud_is_capped_per_student_then_for_everyone(tmp_path):
    s = settings(tmp_path, KT_DAILY_TTS_CHARS="100", KT_DEPLOYMENT_DAILY_TTS_CHARS="150")
    kavya, arun = limits.reading_charge(s, NS(id=1)), limits.reading_charge(s, NS(id=2))
    assert kavya(80) is None
    assert kavya(30) == "daily_limit"  # her own allowance
    assert arun(60) is None
    assert arun(20) == "voice_resting"  # the deployment's total (80 + 60 + 20 > 150)


def test_listening_counts_against_the_deployment_on_the_gemini_path(tmp_path):
    s = settings(tmp_path, KT_DEPLOYMENT_DAILY_SPEECH_SECONDS=str(STT_CHARGE_S))
    guard = SocketGuard(s, NS(id=1), None, "127.0.0.1")
    step = STT_CHARGE_S * PCM_BYTES_PER_S
    assert gated(lambda: guard.charge_speech(step)) is True
    assert gated(lambda: guard.charge_speech(step)) is False and guard.refusal == "voice_resting"
    other = SocketGuard(s, NS(id=2), None, "127.0.0.1")
    assert other.charge_speech(step) is True  # the Sarvam path has its own per-student caps only


def test_the_student_speech_cap_still_says_daily_limit(tmp_path):
    s = settings(tmp_path, KT_DAILY_STT_SECONDS=str(STT_CHARGE_S))
    guard = SocketGuard(s, NS(id=3), None, "127.0.0.1")
    step = STT_CHARGE_S * PCM_BYTES_PER_S
    assert gated(lambda: guard.charge_speech(step)) is True
    assert gated(lambda: guard.charge_speech(step)) is False and guard.refusal == "daily_limit"


def test_text_calls_stop_at_the_deployment_total(tmp_path, monkeypatch):
    s = settings(tmp_path, KT_DEPLOYMENT_DAILY_AI_CALLS="1")
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm")
    monkeypatch.setattr(llm, "_exhausted", {})
    monkeypatch.setattr(llm, "_serve_cap", lambda: limits.take_deployment(s, "ai"))
    calls = []
    monkeypatch.setattr(llm, "_call_gemini", lambda *a, **k: (calls.append(k["model"]), ("{}", {}))[1])
    msgs = [{"role": "user", "content": "x"}]
    assert gated(lambda: llm.complete(msgs, use_cache=False)).provider == "gemini"
    with pytest.raises(llm.LLMUnavailable):
        gated(lambda: llm.complete(msgs, use_cache=False))
    assert len(calls) == 1
    assert llm.providers() == []  # outside the gate Gemini is not reachable at all


def test_the_app_registers_the_text_cap(tmp_path):
    from app.main import create_app

    create_app(settings(tmp_path, KT_DEPLOYMENT_DAILY_AI_CALLS="0"))
    assert gated(llm._serve_cap) is False
