"""The stored language changes only on an explicit request that the student really made, or in
Settings, and each change is logged with its source."""

import asyncio
import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import load_settings
from app.main import create_app
from app.voice.gemini_live import GeminiVoice
from tests.helpers import ORIGIN, sign_up


@pytest.fixture
def world(tmp_path):
    settings = load_settings({"DB_PATH": str(tmp_path / "state" / "app.db"), "LOG_DIR": str(tmp_path / "logs"),
                              "GEMINI_API_KEY": "fake"})
    client = sign_up(TestClient(create_app(settings)))
    me = client.get("/api/me").json()
    me = me.get("profile") or me
    return client, settings, me


def stored(settings, pid):
    conn = db.connect(settings.db_file)
    try:
        return conn.execute("SELECT talk_language FROM profiles WHERE id = ?", (pid,)).fetchone()[0]
    finally:
        conn.close()


def audit(settings):
    path = settings.log_dir / "sessions.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    return [r for r in rows if r["event"] == "talk_language_changed"]


def message(**content):
    base = dict(input_transcription=None, output_transcription=None, interrupted=False, model_turn=None,
                turn_complete=False)
    return NS(server_content=NS(**{**base, **content}), tool_call=None, usage_metadata=None)


def call(name, **args):
    return NS(server_content=None, usage_metadata=None,
              tool_call=NS(function_calls=[NS(id="1", name=name, args=args)]))


def talk(settings, me, steps):
    kid = NS(id=me["id"], klass=me["class"], medium="english", display_name="Kavya",
             talk_language=me["talk_language"])
    replies = []

    async def go():
        async def send(m):
            pass

        voice = GeminiVoice(send, send, settings, kid, send)

        class Live:
            async def send_tool_response(self, function_responses):
                replies.extend(r["response"] for r in function_responses)

        voice._session = Live()
        for step in steps:
            await voice._handle(step)

    asyncio.run(go())
    return replies


def test_speaking_english_never_changes_the_stored_language(world):
    client, settings, me = world
    before = stored(settings, me["id"])
    talk(settings, me, [message(input_transcription=NS(text="what is pressure in simple words")),
                        message(output_transcription=NS(text="Pressure-na force per area dhaan.")),
                        message(turn_complete=True)])
    assert stored(settings, me["id"]) == before and audit(settings) == []


def test_the_model_cannot_switch_the_language_on_its_own(world):
    client, settings, me = world
    before = stored(settings, me["id"])
    got = talk(settings, me, [message(input_transcription=NS(text="what is pressure in simple words")),
                              call("set_language", choice="english", heard="please answer in english")])
    assert got[0]["ok"] is False and stored(settings, me["id"]) == before and audit(settings) == []
    got = talk(settings, me, [call("set_language", choice="english", heard="")])
    assert got[0]["ok"] is False and stored(settings, me["id"]) == before


def test_without_any_words_heard_a_switch_is_refused(world, monkeypatch):
    from app.voice import tools as tools_mod

    monkeypatch.setattr(tools_mod, "HEARD_WAIT_STEPS", 1)
    monkeypatch.setattr(tools_mod.time, "sleep", lambda s: None)
    client, settings, me = world
    before = stored(settings, me["id"])
    got = talk(settings, me, [call("set_language", choice="english", heard="english only please")])
    assert got[0]["ok"] is False and stored(settings, me["id"]) == before


def test_an_explicit_request_is_saved_and_logged_with_its_source(world):
    client, settings, me = world
    got = talk(settings, me, [message(input_transcription=NS(text="Thunai, English only please")),
                              call("set_language", choice="english", heard="english only please")])
    assert got[0]["ok"] is True and stored(settings, me["id"]) == "english"
    (event,) = audit(settings)
    assert (event["old"], event["new"], event["source"], event["profile"]) == (
        me["talk_language"], "english", "voice_tool", me["id"])
    assert "english only" not in json.dumps(event)  # no words are kept


def test_settings_changes_are_logged_and_other_edits_are_not(world):
    client, settings, me = world
    other = "tamil" if me["talk_language"] != "tamil" else "tanglish"
    assert client.patch("/api/me", json={"talk_language": other}, headers=ORIGIN).status_code == 200
    assert client.patch("/api/me", json={"school": "A school"}, headers=ORIGIN).status_code == 200
    assert client.patch("/api/me", json={"talk_language": other}, headers=ORIGIN).status_code == 200  # same value
    (event,) = audit(settings)
    assert event["source"] == "settings" and event["new"] == other
