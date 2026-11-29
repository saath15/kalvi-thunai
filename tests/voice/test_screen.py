"""The assistant knows what the student is looking at: cleaned page reports, the get_screen tool, and
the note given to the live voice. The screen is data and is bounded."""

import asyncio
from types import SimpleNamespace as NS

import pytest

from app.config import load_settings
from app.voice import screen
from app.voice.gemini_live import GeminiVoice
from app.voice.tools import Tools, gemini_declarations

EXERCISE = {"type": "screen", "route": "/app/exercises?x=1", "subject": "science", "unit_no": 1, "page": 11,
            "exercise": {"id": "c9-1-1-1", "part": "I Choose the correct answer", "q_no": 1,
                         "text": "Which is the correct order of length units?",
                         "options": ["a) mm < cm < m < km", "b) mm > cm > m > km"], "selected": "b", "attempts": 1}}


@pytest.fixture
def settings(tmp_path):
    return load_settings({"DB_PATH": str(tmp_path / "state" / "app.db"), "LOG_DIR": str(tmp_path / "logs"),
                          "GEMINI_API_KEY": "fake"})


def test_a_page_report_is_cleaned_and_bounded():
    got = screen.clean({**EXERCISE, "evil": "x" * 9000, "unit_no": 999999, "page": "11",
                        "exercise": {**EXERCISE["exercise"], "text": "Hi\x00 there" + "y" * 900,
                                     "options": ["o"] * 40}})
    assert "evil" not in got and "unit_no" not in got and got["page"] == 11 and got["route"] == "/app/exercises"
    assert len(got["exercise"]["text"]) <= 500 and len(got["exercise"]["options"]) <= 6
    assert "\x00" not in got["exercise"]["text"]
    assert screen.clean("nonsense") == {} and screen.clean(None) == {}


def test_the_description_names_the_page_and_the_question():
    line = screen.describe(screen.clean(EXERCISE))
    assert "Exercises" in line and "unit 1" in line and "question 1" in line
    assert "mm < cm < m < km" in line and "selected: b" in line and "tries so far: 1" in line
    assert screen.describe({}) == ""
    assert "Talk" in screen.describe({"route": "/app/chat"})


def test_the_tool_reports_the_screen_and_the_open_unit_follows_it(settings):
    tools = Tools(settings, NS(id=None, klass=9, medium="english", display_name="Kavya"))
    assert tools.call("get_screen", {})["found"] is False
    tools.set_screen(screen.clean(EXERCISE))
    got = tools.call("get_screen", {})
    assert got["found"] and "question 1" in got["looking_at"] and "practice friend" in got["note"]
    assert tools.current["unit"] == 1  # "next topic" now starts from unit 1
    assert "get_screen" in {f["name"] for f in gemini_declarations()[0]["function_declarations"]}


def test_the_live_voice_gets_the_screen_at_the_start_and_never_a_pushed_note(settings):
    kid = NS(id=None, klass=9, medium="english", display_name="Kavya", talk_language="tanglish")
    sent = []

    async def go():
        voice = GeminiVoice(None, None, settings, kid, None)
        voice.tools.screen = screen.clean(EXERCISE)
        start_text = voice.config()["system_instruction"]

        class Live:
            async def send_client_content(self, **kw):
                sent.append(kw)

            async def send_realtime_input(self, **kw):
                sent.append(kw)

        voice._session = Live()
        await voice.set_screen(screen.clean({**EXERCISE, "exercise": {**EXERCISE["exercise"], "selected": "a"}}))
        return start_text, voice

    start_text, voice = asyncio.run(go())
    assert "Their screen right now" in start_text and "question 1" in start_text
    assert sent == []  # a pushed note could be answered as if it were a question: it asks get_screen instead
    assert "selected: a" in voice.tools.get_screen()["looking_at"]


def test_the_socket_stores_the_report_and_ignores_junk(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.helpers import sign_up

    app = create_app(load_settings({"DB_PATH": str(tmp_path / "a.db"), "LOG_DIR": str(tmp_path / "l")}))
    with sign_up(TestClient(app)).websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "screen", "route": "/app/chat", "exercise": "not a dict"})
        ws.send_json({"type": "screen", "route": ["bad"]})
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}  # nothing broke
