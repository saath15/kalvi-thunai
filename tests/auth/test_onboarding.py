import json

import pytest

from app.auth.onboarding import get_llm_client

from .conftest import ORIGIN


class FakeLLM:
    def __init__(self, reply: dict | str, available: bool = True):
        self.reply = reply
        self._available = available
        self.calls: list[list[dict]] = []

    def available(self) -> bool:
        return self._available

    def complete_json(self, messages):
        self.calls.append(messages)
        return self.reply if isinstance(self.reply, str) else json.dumps(self.reply,
                                                                        ensure_ascii=False)


@pytest.fixture
def fake(app):
    holder = {}

    def use(reply, available=True):
        holder["llm"] = FakeLLM(reply, available)
        app.dependency_overrides[get_llm_client] = lambda: holder["llm"]
        return holder["llm"]

    yield use
    app.dependency_overrides.clear()


def _parse(client, step, transcript="ஒன்பதாம் வகுப்பு", context=None):
    return client.post("/api/onboarding/parse",
                       json={"step": step, "transcript": transcript, "context": context or {}},
                       headers=ORIGIN)


def test_class_step_returns_typed_value(client, fake):
    llm = fake({"function": "set_class",
                "arguments": {"value": 9, "readback_ta": "நீங்கள் 9-ஆம் வகுப்பு, சரியா?",
                              "confidence": 0.93}})
    res = _parse(client, "class")
    assert res.status_code == 200
    body = res.json()
    assert body["value"] == 9 and body["confidence"] == 0.93 and body["needs_retry"] is False
    assert body["readback_ta"].startswith("நீங்கள்")
    system = llm.calls[0][0]["content"]
    assert "set_class" in system and '"maximum": 10' in system


def test_out_of_range_or_wrong_function_needs_retry(client, fake):
    fake({"function": "set_class", "arguments": {"value": 12, "readback_ta": "x",
                                                 "confidence": 0.9}})
    body = _parse(client, "class").json()
    assert body["value"] is None and body["needs_retry"] is True
    fake({"function": "unclear", "arguments": {"readback_ta": "மீண்டும் சொல்லுங்கள்"}})
    body = _parse(client, "class").json()
    assert body["value"] is None and body["readback_ta"] == "மீண்டும் சொல்லுங்கள்"
    fake("not json at all")
    assert _parse(client, "class").json()["needs_retry"] is True


def test_enum_and_yes_no_and_username_steps(client, fake):
    fake({"function": "set_board", "arguments": {"value": "TN_STATE_BOARD", "readback_ta": "ok",
                                                 "confidence": 0.8}})
    assert _parse(client, "board", "samacheer").json()["value"] == "TN_STATE_BOARD"
    fake({"function": "answer_yes_no", "arguments": {"value": True, "readback_ta": "",
                                                     "confidence": 1}})
    assert _parse(client, "yes_no", "ஆமாம்").json()["value"] is True
    fake({"function": "choose_username", "arguments": {"value": "Kavin2", "readback_ta": "ok",
                                                       "confidence": 0.7}})
    assert _parse(client, "username", "second one",
                  {"options": ["kavin1", "kavin2"]}).json()["value"] == "kavin2"
    fake({"function": "set_medium", "arguments": {"value": "hindi", "readback_ta": "x",
                                                  "confidence": 0.9}})
    assert _parse(client, "medium", "hindi").json()["value"] is None


@pytest.mark.parametrize("step", ["password", "pin", "parent_pin", "PIN", "new_password"])
def test_parse_refuses_secret_steps(client, fake, step):
    llm = fake({"function": "x", "arguments": {}})
    res = _parse(client, step, "four eight two six")
    assert res.status_code == 400
    assert res.json()["error"] == "typed_only"
    assert llm.calls == []  # the transcript never reached a model


def test_keyless_returns_503_key_not_set(client, monkeypatch):
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    res = _parse(client, "class")
    assert res.status_code == 503
    assert res.json()["error"] == "key not set"
    # Secret steps are still refused without a key, and typed sign-up still works.
    assert _parse(client, "password").status_code == 400
    from .conftest import class6
    assert client.post("/api/profiles", json=class6(), headers=ORIGIN).status_code == 201


def test_unknown_step(client, fake):
    fake({})
    assert _parse(client, "favourite_colour").status_code == 422
