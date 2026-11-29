import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import usage
from app.config import load_settings
from app.main import create_app
from app.voice.tts import SarvamTTS, TTSError

from .auth.test_admin import _admin_login, _create_admin  # reuse the admin helpers


def test_price_math_matches_the_published_prices():
    assert usage.cost_stt(60) == pytest.approx(0.49)
    assert usage.cost_tts(1000) == pytest.approx(2.0)
    assert usage.cost_llm(1_000_000, 0) == pytest.approx(10.0)
    assert usage.cost_llm(0, 1_000_000) == pytest.approx(25.0)
    assert usage.cost_stt(-5) == 0 and usage.cost_tts(-1) == 0


def test_totals_log_and_restart(tmp_path):
    m = usage.UsageMeter(tmp_path, budget_inr=10, persist=True)
    m.record_stt(120)
    m.record_tts(500)
    m.record_llm(2000, 1000, model="sarvam-105b-conversations")
    t = m.totals()
    assert t["stt_seconds"] == 120 and t["tts_chars"] == 500
    assert t["llm_tokens"] == 3000 and t["sarvam_calls"] == 3
    assert t["used_inr"] == pytest.approx(0.98 + 1.0 + 0.02 + 0.025, abs=1e-3)
    lines = (tmp_path / "usage.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3 and json.loads(lines[0])["kind"] == "stt"
    again = usage.UsageMeter(tmp_path, budget_inr=10, persist=True)  # rebuilt from the log
    assert again.totals()["used_inr"] == t["used_inr"]


def test_other_providers_are_logged_with_zero_cost(tmp_path):
    m = usage.UsageMeter(tmp_path, budget_inr=1, persist=True)
    assert m.record_llm(5000, 800, provider="gemini", model="flash") == 0
    t = m.totals()
    assert t["used_inr"] == 0 and t["other_provider_llm_tokens"] == 5800
    assert not m.over_budget


def test_soft_cap(tmp_path):
    m = usage.UsageMeter(tmp_path, budget_inr=1.0, persist=True)
    assert not m.over_budget
    m.record_tts(600)  # 1.2 rupees
    assert m.over_budget and m.totals()["remaining_inr"] == 0


def test_metering_never_breaks_when_the_log_is_unwritable(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    m = usage.UsageMeter(blocker / "sub", budget_inr=5, persist=True)  # a path under a file cannot be created
    m.record_tts(100)
    assert m.totals()["tts_chars"] == 100


def _tts(tmp_path, meter, calls):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, content=b"\x01\x00" * 2400)

    return SarvamTTS("test-key", cache_dir=tmp_path / "tts", transport=httpx.MockTransport(handler),
                     meter=meter)


@pytest.mark.anyio
async def test_tts_records_characters_once_and_cache_is_free(tmp_path):
    meter = usage.UsageMeter(None, budget_inr=50)
    calls: list = []
    tts = _tts(tmp_path, meter, calls)
    line = "வணக்கம் கவிதா"
    await tts.synth(line)
    await tts.synth(line)  # served from the clip cache, no second provider call
    assert len(calls) == 1
    assert meter.totals()["tts_chars"] == len(line)


@pytest.mark.anyio
async def test_tts_stops_spending_past_the_cap_but_cached_audio_still_plays(tmp_path):
    meter = usage.UsageMeter(None, budget_inr=0.01)
    calls: list = []
    tts = _tts(tmp_path, meter, calls)
    cached, fresh = "வணக்கம் கவிதா", "இன்னொரு முறை சொல்லு"
    await tts.synth(cached)  # first call spends past the cap
    assert meter.over_budget
    assert await tts.synth(cached)  # still plays from the cache
    with pytest.raises(TTSError) as err:
        await tts.synth(fresh)
    assert err.value.code == "budget_exhausted"
    assert len(calls) == 1


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_health_reports_budget_exhausted_and_admin_usage_needs_an_admin(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    settings = load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
                              "DB_PATH": str(tmp_path / "state" / "app.db"),
                              "SARVAM_BUDGET_INR": "1"})
    app = create_app(settings)
    client = TestClient(app)
    assert client.get("/api/features").json()["budget_exhausted"] is False
    assert client.get("/api/admin/usage").status_code == 401  # no admin session
    code, _ = _create_admin(app)
    assert code == 0
    assert _admin_login(client).status_code == 200
    body = client.get("/api/admin/usage").json()
    assert body["budget_inr"] == 1.0 and body["used_inr"] == 0 and body["over_budget"] is False
    usage.get_meter().record_tts(1000)  # 2 rupees, past the 1 rupee cap
    assert client.get("/api/features").json()["budget_exhausted"] is True
    assert client.get("/api/admin/usage").json()["over_budget"] is True


def test_budget_setting_is_read_and_defaults():
    assert load_settings({}).sarvam_budget_inr == 80.0
    assert load_settings({"SARVAM_BUDGET_INR": "25.5"}).sarvam_budget_inr == 25.5
    assert load_settings({"SARVAM_BUDGET_INR": "abc"}).sarvam_budget_inr == 80.0
    assert load_settings({"SARVAM_BUDGET_INR": "-3"}).sarvam_budget_inr == 80.0


def test_offline_runs_do_not_write_the_usage_log(tmp_path):
    """conftest sets KT_NO_USAGE_LOG=1, so a default meter keeps totals in memory only."""
    m = usage.UsageMeter(tmp_path, budget_inr=5)
    m.record_tts(100)
    assert not (tmp_path / "usage.jsonl").exists() and m.totals()["tts_chars"] == 100
