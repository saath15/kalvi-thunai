"""Voice command router: exact behaviour per action with a fake LLM (no network)."""

import json

import pytest
from fastapi.testclient import TestClient

from app.book.llm import LLMUnavailable
from app.config import load_settings
from app.main import create_app
from app.voice import router as R
from app.voice.router_api import get_router_complete

from .auth.conftest import ORIGIN, class6, class9

CTX = {
    "screen": "learn",
    "profile": {"name": "Student A", "class": 8, "medium": "tamil", "talk_language": "tanglish"},
    "topics": [{"id": "t-001", "title_en": "Topic One", "title_ta": "தலைப்பு ஒன்று"},
               {"id": "t-002", "title_en": "Topic Two", "title_ta": "தலைப்பு இரண்டு"}],
}


class FakeLLM:
    """Returns scripted replies in order and records every prompt it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, messages):
        self.calls.append(messages)
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)


def call(function, arguments=None, confidence=0.9, readback="சரி"):
    out = {"function": function, "confidence": confidence, "readback": readback}
    if arguments is not None:
        out["arguments"] = arguments
    return out


def run(reply, transcript="some words", ctx=CTX):
    fake = FakeLLM(reply)
    return R.route(transcript, ctx, complete=fake), fake


# ---- every action ---------------------------------------------------------------------------

@pytest.mark.parametrize("screen", R.SCREENS)
def test_navigate_every_screen(screen):
    cmd, _ = run(call("navigate", {"screen": screen}))
    assert (cmd.action, cmd.args, cmd.needs_confirmation) == ("navigate", {"screen": screen}, False)
    assert cmd.confidence == 0.9


def test_navigate_to_screen_not_offered_is_none():
    ctx = {**CTX, "screens": ["learn", "progress"]}
    cmd, fake = run(call("navigate", {"screen": "library"}), ctx=ctx)
    assert cmd.action == "none" and len(fake.calls) == 2  # retried once, then none
    assert '"library"' not in fake.calls[0][0]["content"]  # only offered screens in the schema


def test_start_lesson_grounds_to_context_topic():
    cmd, _ = run(call("start_lesson", {"topic": "Topic Two"}))
    assert cmd.action == "start_lesson"
    assert cmd.args == {"topic": "Topic Two", "topic_id": "t-002"}
    cmd, _ = run(call("start_lesson", {"topic": "தலைப்பு ஒன்று"}))
    assert cmd.args == {"topic": "Topic One", "topic_id": "t-001"}


def test_start_lesson_unknown_topic_keeps_words_without_id():
    cmd, _ = run(call("start_lesson", {"topic": "  something  else "}))
    assert cmd.args == {"topic": "something else", "topic_id": None}
    assert cmd.needs_confirmation is False


def test_ask_doubt():
    cmd, _ = run(call("ask_doubt", {"text": "why is the sky blue"}))
    assert cmd.action == "ask_doubt" and cmd.args == {"text": "why is the sky blue"}


@pytest.mark.parametrize("chapter", [3, "Light", None])
def test_revise(chapter):
    cmd, _ = run(call("revise", {"chapter": chapter}))
    assert cmd.action == "revise" and cmd.args == {"chapter": chapter}


@pytest.mark.parametrize("period", ["week", "month", "all"])
def test_show_report(period):
    cmd, _ = run(call("show_report", {"period": period}))
    assert cmd.action == "show_report" and cmd.args == {"period": period}


def test_show_report_defaults_to_week():
    cmd, _ = run(call("show_report", {}))
    assert cmd.args == {"period": "week"}


def test_switch_profile_needs_confirmation():
    cmd, _ = run(call("switch_profile", {"name": "Student B"}, readback=""))
    assert cmd.action == "switch_profile" and cmd.args == {"name": "Student B"}
    assert cmd.needs_confirmation is True
    assert cmd.readback == R.LINES["confirm"]["tanglish"]  # never an empty confirmation


def test_logout_is_switch_profile_without_name_and_confirms():
    cmd, _ = run(call("switch_profile", {"name": None}))
    assert cmd.args == {"name": None} and cmd.needs_confirmation is True


@pytest.mark.parametrize("field,value,expected,confirm", [
    ("name", "  New   Name ", "New Name", True),
    ("class", 9, 9, True),
    ("class", "7", 7, True),
    ("school", "Some School", "Some School", False),
    ("medium", "english", "english", False),
    ("talk_language", "english", "english", False),
    ("voice_speed", 0.8, 0.8, False),
])
def test_change_setting(field, value, expected, confirm):
    cmd, _ = run(call("change_setting", {"field": field, "value": value}))
    assert cmd.action == "change_setting"
    assert cmd.args == {"field": field, "value": expected}
    assert cmd.needs_confirmation is confirm


def test_model_cannot_turn_off_confirmation():
    reply = {**call("change_setting", {"field": "class", "value": 10}), "needs_confirmation": False}
    cmd, _ = run(reply)
    assert cmd.needs_confirmation is True


@pytest.mark.parametrize("field,value", [("class", 11), ("class", 5), ("voice_speed", 3),
                                         ("medium", "hindi"), ("talk_language", "french"),
                                         ("password", "x"), ("pin", "1234"), ("name", "")])
def test_change_setting_bad_values_become_none(field, value):
    cmd, fake = run(call("change_setting", {"field": field, "value": value}))
    assert cmd.action == "none" and cmd.args == {} and len(fake.calls) == 2


@pytest.mark.parametrize("action", ["repeat", "slower", "stop", "help", "not_understood"])
def test_no_arg_actions(action):
    cmd, _ = run(call(action))
    assert (cmd.action, cmd.args, cmd.needs_confirmation) == (action, {}, False)


def test_none_from_model_speaks_unclear():
    cmd, _ = run(call("none"))
    assert cmd.action == "none" and cmd.say == R.LINES["unclear"]["tanglish"]


# ---- secrets --------------------------------------------------------------------------------

def test_password_or_pin_is_refused_and_never_echoed():
    secret_echo = {"function": "refuse_secret", "arguments": {"value": "4826"},
                   "confidence": 1, "readback": "your PIN is 4826"}
    cmd, _ = run(secret_echo, transcript="my pin is 4826")
    assert cmd.action == "none" and cmd.refused == "secret"
    assert cmd.say == R.LINES["secret"]["tanglish"]
    dumped = json.dumps(cmd.model_dump(), ensure_ascii=False)
    assert "4826" not in dumped and cmd.readback == "" and cmd.args == {}


def test_secret_refusal_in_each_talk_language():
    for talk in R.TALK_LANGS:
        ctx = {**CTX, "profile": {**CTX["profile"], "talk_language": talk}}
        cmd, _ = run(call("refuse_secret"), ctx=ctx)
        assert cmd.say == R.LINES["secret"].get(talk, R.LINES["secret"]["english"])


def test_schema_offers_refuse_secret_and_no_secret_setting():
    msgs = R.messages_for("x", CTX)
    fns = {f["name"]: f for f in R.functions(list(R.SCREENS))}
    assert "refuse_secret" in fns
    assert fns["change_setting"]["parameters"]["properties"]["field"]["enum"] == list(R.SETTING_FIELDS)
    assert "refuse_secret" in msgs[0]["content"]


# ---- bad replies ----------------------------------------------------------------------------

def test_bad_json_retries_once_then_succeeds():
    fake = FakeLLM("not json at all", call("help"))
    cmd = R.route("help", CTX, complete=fake)
    assert cmd.action == "help" and len(fake.calls) == 2
    assert fake.calls[1][-1]["role"] == "user"  # the retry nudges for valid JSON


def test_bad_json_twice_is_none():
    fake = FakeLLM("{oops", "still not json")
    cmd = R.route("help", CTX, complete=fake)
    assert cmd.action == "none" and len(fake.calls) == 2
    assert cmd.say == R.LINES["unclear"]["tanglish"]


def test_fenced_json_is_accepted():
    cmd, _ = run("```json\n" + json.dumps(call("stop")) + "\n```")
    assert cmd.action == "stop"


@pytest.mark.parametrize("reply", [call("delete_profile"), call("logout"), call("rm -rf"),
                                   {"arguments": {}}, [1, 2], "42"])
def test_unknown_action_is_none(reply):
    cmd, fake = run(reply)
    assert cmd.action == "none" and len(fake.calls) == 2


def test_bad_arguments_are_none():
    cmd, _ = run(call("navigate", {"screen": "admin"}))
    assert cmd.action == "none"
    cmd, _ = run(call("ask_doubt", {"text": ""}))
    assert cmd.action == "none"


def test_confidence_is_clamped():
    cmd, _ = run(call("help", confidence=7))
    assert cmd.confidence == 1.0
    cmd, _ = run(call("help", confidence="high"))
    assert cmd.confidence == 0.5


def test_llm_unavailable_is_none_with_spoken_fallback():
    fake = FakeLLM(LLMUnavailable("no key"))
    cmd = R.route("progress", CTX, complete=fake)
    assert cmd.action == "none" and cmd.say == R.LINES["unavailable"]["tanglish"]


def test_empty_transcript_never_calls_the_llm():
    fake = FakeLLM(call("help"))
    cmd = R.route("   ", CTX, complete=fake)
    assert cmd.action == "none" and fake.calls == []


def test_prompt_is_short_and_carries_context():
    msgs = R.messages_for("progress kaattu", CTX)
    assert len(msgs[0]["content"]) < 3000
    user = json.loads(msgs[1]["content"])
    assert user["said"] == "progress kaattu"
    assert user["context"]["profile"]["talk_language"] == "tanglish"
    assert [t["id"] for t in user["context"]["topics"]] == ["t-001", "t-002"]
    assert "Tanglish" in msgs[0]["content"]


# ---- HTTP -----------------------------------------------------------------------------------

@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    monkeypatch.delenv("AUTH_ALLOWED_ORIGINS", raising=False)
    settings = load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
                              "DB_PATH": str(tmp_path / "state" / "app.db")})
    return create_app(settings)


def test_api_requires_student_session(app):
    c = TestClient(app)
    r = c.post("/api/voice/command", json={"transcript": "help"}, headers=ORIGIN)
    assert r.status_code == 401 and r.json()["error"] == "not_signed_in"


def test_api_rejects_cross_site(app):
    c = TestClient(app)
    r = c.post("/api/voice/command", json={"transcript": "help"},
               headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_api_routes_with_session_profile(app):
    fake = FakeLLM(call("show_report", {"period": "month"}))
    app.dependency_overrides[get_router_complete] = lambda: fake
    c = TestClient(app)
    assert c.post("/api/profiles", json=class6(), headers=ORIGIN).status_code == 201
    assert c.post("/api/profiles", json=class9(), headers=ORIGIN).status_code == 201
    # signed in as the Class 9 child (the last sign-up); the client claims to be someone else
    r = c.post("/api/voice/command", headers=ORIGIN, json={
        "transcript": "intha maasam report kaattu",
        "context": {"screen": "learn", "profile": {"name": "Someone Else", "class": 6,
                                                   "talk_language": "tamil"}}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["action"] == "show_report" and body["args"] == {"period": "month"}
    assert set(body) == {"action", "args", "confidence", "needs_confirmation", "readback", "say",
                         "refused"}
    sent = json.loads(fake.calls[0][1]["content"])["context"]
    assert sent["profile"] == {"name": "Meena Kumar", "class": 9, "medium": "english",
                               "talk_language": "tanglish"}
    assert sent["profile_names"] == ["கவின்"]  # siblings' names only, for switch_profile


@pytest.mark.parametrize("said", ["புரியல", "innum easy-a sollu", "konjam simple-a sollu",
                                  "I don't get it"])
def test_not_understood_in_tamil_tanglish_english(said):
    fake = FakeLLM(call("not_understood"))
    cmd = R.route(said, CTX, complete=fake)
    assert (cmd.action, cmd.args, cmd.needs_confirmation) == ("not_understood", {}, False)
    assert json.loads(fake.calls[0][1]["content"])["said"] == said
    assert '"not_understood"' in fake.calls[0][0]["content"]  # offered in the typed schema


@pytest.mark.parametrize("said,when", [("நான் நேத்து என்ன படிச்சேன்?", "yesterday"),
                                       ("naan nethu enna padichen?", "yesterday"),
                                       ("what did we study this week?", "week")])
def test_recall_history_in_three_languages(said, when):
    fake = FakeLLM(call("recall_history", {"when": when, "about": None}))
    cmd = R.route(said, CTX, complete=fake)
    assert cmd.action == "recall_history" and cmd.args == {"when": when, "about": None}
    assert cmd.needs_confirmation is False


def test_recall_history_bad_when_is_none():
    cmd, _ = run(call("recall_history", {"when": "last year"}))
    assert cmd.action == "none"
