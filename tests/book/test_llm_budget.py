"""The LLM client logs every call to the usage meter and leaves Sarvam once the soft cap is hit.
All provider calls here are fakes; nothing goes to the network."""

import pytest

from app import usage
from app.book import llm


@pytest.fixture
def fake_keys(monkeypatch, tmp_path):
    keys = {"SARVAM_API_KEY": "fake-s", "GEMINI_API_KEY": "fake-g"}
    monkeypatch.setattr(llm, "get_key", lambda name: keys.get(name))
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm")
    monkeypatch.setattr(llm, "_exhausted_file", lambda: tmp_path / "ex.json")
    llm._exhausted.clear()
    monkeypatch.setattr(llm, "_book_build", True)  # these tests are about the offline book build
    calls = []

    def sarvam(messages, key, *, model="", **kw):
        calls.append(("sarvam", model))
        llm._record("sarvam", model, messages, '{"ok": 1}', {"in": 200_000, "out": 200_000})
        return '{"ok": 1}', {"in": 200_000, "out": 200_000}

    def gemini(messages, key, *, model="", **kw):
        calls.append(("gemini", model))
        llm._record("gemini", model, messages, '{"ok": 2}', {"in": 10, "out": 5})
        return '{"ok": 2}', {"in": 10, "out": 5}

    monkeypatch.setattr(llm, "_call_sarvam", sarvam)
    monkeypatch.setattr(llm, "_call_gemini", gemini)
    return calls


def msgs(n):
    return [{"role": "user", "content": f"question {n}"}]


def test_sarvam_first_then_gemini_when_over_budget(fake_keys, tmp_path):
    meter = usage.configure(tmp_path / "logs", budget_inr=5.0)
    r1 = llm.complete(msgs(1), json_mode=True, model="sarvam")
    assert r1.provider == "sarvam" and r1.cost_inr == pytest.approx(7.0)
    assert meter.over_budget  # 200k in + 200k out = 2 + 5 rupees, cap 5
    r2 = llm.complete(msgs(2), json_mode=True, model="sarvam")
    assert r2.provider == "gemini"
    t = meter.totals()
    assert t["sarvam_calls"] == 1 and t["used_inr"] == pytest.approx(7.0)
    assert t["other_provider_llm_tokens"] == 15  # the Gemini call is logged at cost 0


def test_gemini_only_mode_never_touches_sarvam(fake_keys, tmp_path):
    usage.configure(tmp_path / "logs", budget_inr=80.0)
    r = llm.complete(msgs(3), model="gemini")
    assert r.provider == "gemini"
    assert all(p == "gemini" for p, _ in fake_keys)


def test_daily_quota_rotates_to_the_next_gemini_model(fake_keys, monkeypatch, tmp_path):
    usage.configure(tmp_path / "logs", budget_inr=80.0)
    first = llm.GEMINI_MODELS[0]

    def gemini(messages, key, *, model="", **kw):
        if model == first:
            llm._mark_exhausted(model)
            raise llm.LLMUnavailable(f"gemini {model} daily quota used up")
        return '{"ok": 3}', {"in": 1, "out": 1}

    monkeypatch.setattr(llm, "_call_gemini", gemini)
    r = llm.complete(msgs(4), model="gemini")
    assert r.model == llm.GEMINI_MODELS[1]
    assert first not in llm.gemini_models()


def test_cached_answers_cost_nothing(fake_keys, tmp_path):
    usage.configure(tmp_path / "logs", budget_inr=80.0)
    llm.complete(msgs(5), model="sarvam")
    again = llm.complete(msgs(5), model="sarvam")
    assert again.cached and again.cost_inr == 0.0
    assert len(fake_keys) == 1


def test_a_running_server_never_calls_gemini(fake_keys, monkeypatch, tmp_path):
    """With a Gemini key set, over budget, or asked for by name: students' words never go there."""
    monkeypatch.setattr(llm, "_book_build", False)
    meter = usage.configure(tmp_path / "logs", budget_inr=5.0)
    assert [p for p, _m, _k in llm.providers()] == ["sarvam"]
    assert llm.providers("gemini") == []
    llm.complete(msgs(6), json_mode=True)
    assert meter.over_budget and llm.providers() == []
    for choice in (None, "sarvam", "gemini"):
        with pytest.raises(llm.LLMUnavailable):
            llm.complete(msgs(7), model=choice)
        with pytest.raises(llm.LLMUnavailable):
            next(llm.stream(msgs(8), model=choice))
    assert all(provider == "sarvam" for provider, _ in fake_keys)


def test_only_the_book_command_line_turns_gemini_on():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "app"
    callers = {p.relative_to(root).as_posix() for p in root.rglob("*.py")
               if "allow_gemini_for_book_build()" in p.read_text(encoding="utf-8")}
    # the two offline commands (book build, exercise answer keys): textbook text only, never a request
    assert callers == {"book/llm.py", "book/__main__.py", "practice/keys.py"}


def test_sarvam_105b_request_turns_reasoning_off():
    body = llm._sarvam_body([], json_mode=True, max_tokens=10, temperature=0, stream=False,
                            model="sarvam-105b")
    assert "reasoning_effort" in body and body["reasoning_effort"] is None
    assert body["response_format"] == {"type": "json_object"}
