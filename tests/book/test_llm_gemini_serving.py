"""The text client on the Gemini path (a request that passed app/provider.py): lite models first,
no sleeping between tries, daily quota remembered, never Sarvam, every answer cached."""

import contextvars
import json

import httpx
import pytest

from app import provider
from app.book import llm
from app.brain.understand import Understand


class Res:
    def __init__(self, status, body):
        self.status_code, self._body = status, body
        self.text = json.dumps(body)

    def json(self):
        return self._body


def ok(text):
    return Res(200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                     "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}})


@pytest.fixture
def gated(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm")
    monkeypatch.setattr(llm, "_exhausted", {})
    monkeypatch.setattr(llm, "_serve_cap", None)
    monkeypatch.setattr(llm, "sarvam_allowed", lambda: True)  # the global meter is shared by tests
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("SARVAM_API_KEY", "fake")
    monkeypatch.setattr(llm.time, "sleep", lambda s: (_ for _ in ()).throw(AssertionError("slept")))
    calls = []

    def post(url, headers=None, json=None, timeout=None):
        model = url.split("/models/")[1].split(":")[0]
        calls.append((model, timeout, json["generationConfig"]["thinkingConfig"]["thinkingLevel"]))
        return post.reply(model)

    post.reply = lambda model: ok('{"reply": "yes"}')
    monkeypatch.setattr(llm.httpx, "post", post)
    monkeypatch.setattr(llm, "_call_sarvam", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sarvam")))

    def run(fn):
        def inner():
            provider.use_gemini(True)
            return fn()
        return contextvars.copy_context().run(inner)

    return run, calls, post


MSGS = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]


def test_lite_models_first_and_a_sarvam_model_name_means_nothing(gated):
    run, calls, _ = gated
    res = run(lambda: llm.complete(MSGS, json_mode=True, max_tokens=50, model="sarvam:sarvam-105b-conversations"))
    assert res.provider == "gemini" and res.model == "gemini-3.5-flash-lite" and res.cost_inr == 0
    assert calls == [("gemini-3.5-flash-lite", 6.0, "minimal")]
    again = run(lambda: llm.complete(MSGS, json_mode=True, max_tokens=50))
    assert again.cached and len(calls) == 1  # the cache answers the second time


def test_a_busy_or_spent_model_gives_way_at_once_and_quota_is_remembered(gated):
    run, calls, post = gated

    def reply(model):
        if model == "gemini-3.5-flash-lite":
            raise httpx.ReadTimeout("timed out")
        if model == "gemini-3.1-flash-lite":
            return Res(429, {"error": {"message": "GenerateRequestsPerDayPerProjectPerModel"}})
        return ok('{"reply": "no"}')

    post.reply = reply
    res = run(lambda: llm.complete(MSGS, json_mode=True, max_tokens=50, use_cache=False))
    assert [c[0] for c in calls] == ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", llm.GEMINI_MODEL]
    assert res.model == llm.GEMINI_MODEL and calls[-1][2] == llm.GEMINI_THINKING
    assert "gemini-3.1-flash-lite" not in run(llm.gemini_models)
    calls.clear()
    run(lambda: llm.complete(MSGS, json_mode=True, max_tokens=50, use_cache=False))
    assert "gemini-3.1-flash-lite" not in [c[0] for c in calls]


def test_only_gemini_behind_the_gate_and_never_gemini_outside_it(gated):
    run, _, _ = gated
    assert {p for p, _m, _k in run(llm.providers)} == {"gemini"}
    assert {p for p, _m, _k in llm.providers()} == {"sarvam"}


def test_the_lesson_scorer_reaches_gemini(gated):
    run, calls, post = gated
    post.reply = lambda model: ok('{"reply": "yes", "finished": true}')
    reply = run(lambda: Understand().interpret("mudinjiduchu", "Teach me"))
    assert reply.ok and reply.finished and calls[0][0] == "gemini-3.5-flash-lite"


def test_streams_mark_a_spent_model_too(gated, monkeypatch):
    run, _, _ = gated
    seen = []

    class Stream:
        def __init__(self, model):
            self.model = model
            self.status_code = 429 if model == "gemini-3.5-flash-lite" else 200
            self.text = "GenerateRequestsPerDayPerProjectPerModel"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b""

        def iter_lines(self):
            yield 'data: {"candidates": [{"content": {"parts": [{"text": "Vanakkam"}]}}]}'

    def fake_stream(method, url, headers=None, json=None, timeout=None):
        model = url.split("/models/")[1].split(":")[0]
        seen.append((model, timeout))
        return Stream(model)

    monkeypatch.setattr(llm.httpx, "stream", fake_stream)
    out = run(lambda: list(llm.stream(MSGS, timeout=20)))
    assert out == [("gemini", "Vanakkam")]
    assert seen == [("gemini-3.5-flash-lite", 6.0), ("gemini-3.1-flash-lite", 6.0)]
    assert "gemini-3.5-flash-lite" not in run(llm.gemini_models)
