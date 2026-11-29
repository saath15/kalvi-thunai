"""The textbook as exact nodes: the map, the tools the voice reads with, and what reaches the
screen and the history. Uses the committed tables of contents and packs, as a fresh clone would."""

import asyncio
from types import SimpleNamespace as NS

import pytest

from app import db
from app.book.booktree import BookTree
from app.config import load_settings
from app.history.store import HistoryStore
from app.voice.gemini_live import GeminiVoice
from app.voice.persona import system_instruction
from app.voice.tools import Tools, gemini_declarations


@pytest.fixture
def settings(tmp_path):
    return load_settings({"DB_PATH": str(tmp_path / "state" / "app.db"), "LOG_DIR": str(tmp_path / "logs"),
                          "GEMINI_API_KEY": "fake"})


def student(klass=9, medium="english", **extra):
    return NS(id=None, klass=klass, medium=medium, display_name="Kavya Raman", talk_language="tanglish", **extra)


def tools_for(settings, klass=9, medium="english", books=True):
    tools = Tools(settings, student(klass, medium))
    if not books:  # a fresh clone: no parsed book text
        tools.tree.book_chunks = lambda book_id: []
    return tools


def test_the_map_knows_every_unit_including_the_one_the_model_denied():
    tree = BookTree()
    text = tree.map_text(9)
    assert "25 units" in text
    for unit in ("3 Fluids", "4 Electric Charge and Electric Current", "12 Periodic Classification of Elements"):
        assert unit in text
    assert [u["no"] for _b, u in tree.units(9)] == list(range(1, 26))
    assert "(Force and Pressure)" in tree.map_text(8, "ta")  # Tamil titles carry the English ones


def test_a_unit_is_read_from_its_node_and_shown_as_a_card(settings):
    tools = tools_for(settings, books=False)
    unit = tools.call("open_unit", {"unit_no": 3})
    assert unit["title"] == "Fluids" and unit["page"] == 26
    assert len(unit["sections"]) == 9 and {"3.1", "3.6"} <= {x["section"] for x in unit["sections"]}
    assert unit["key_ideas"] and "thrust" in unit["text"].lower()  # from the packs' book sentences
    card = tools.take_card()
    assert card["title"] == "Unit 3: Fluids" and card["sources"][0] == {"kind": "book", "page": 26, "title": "Fluids"}
    assert tools.take_card() is None
    assert tools.take_nodes() == [{"class": 9, "unit_no": 3, "page": 26}]
    assert "unit 3, Fluids" in tools.where()


def test_follow_ups_move_from_the_open_section(settings):
    tools = tools_for(settings, books=False)
    first = tools.open_topic("3.1")
    assert first["title"] == "Thrust and Pressure" and first["key_ideas"]
    after = tools.open_topic("next")
    assert after["unit"] == 3 and after["section"] != "3.1"
    assert tools.open_topic("previous")["section"] == "3.1"
    assert tools.open_topic("c9-3.1")["section"] == "3.1"  # a topic id works too
    assert tools.open_topic("3")["title"] == "Fluids"  # a bare number is the unit
    missing = tools.open_topic("3.99")
    assert missing["found"] is False and missing["sections"]


def test_a_section_can_be_asked_by_name_and_a_page_means_their_own_book(settings):
    tools = tools_for(settings, books=False)
    named = tools.open_topic("pascal's law")
    assert named["found"] and named["unit"] == 3 and "Pascal" in named["title"]
    assert tools.open_topic("zzz qqq nothing")["found"] is False
    tools.open_unit(1, klass=8)  # wandered into a lower class
    assert tools.open_topic("next")["class"] == 8  # follow-ups stay there
    assert tools.get_page(26)["class"] == 9  # a bare page is their own book


def test_only_their_own_class_and_below(settings):
    nine = tools_for(settings, klass=9, books=False)
    assert nine.open_unit(1, klass=8)["found"] is True
    assert "higher" in nine.open_unit(1, klass=10)["note"]
    six = tools_for(settings, klass=6, books=False)
    assert "higher" in six.list_units(klass=9)["note"]
    terms = six.list_units()  # the three term books of class 6, in order
    assert terms["class"] == 6 and terms["count"] == len(six.tree.units(6, "en", "science")) > 7
    ten = tools_for(settings, klass=10, books=False)  # class 10 has its own book now
    assert ten.list_units()["class"] == 10 and "no class 10 book" not in ten.book_map()


def test_a_missing_unit_returns_the_real_list(settings):
    answer = tools_for(settings, books=False).open_unit(40)
    assert answer["found"] is False and len(answer["units"]) == 25


def test_calls_are_checked(settings):
    tools = tools_for(settings, books=False)
    assert tools.call("drop_database", {}) == {"error": "unknown tool"}
    assert "unit_no" in tools.call("open_unit", {})["error"]
    assert tools.call("open_unit", {"unit_no": "3", "surprise": 1})["title"] == "Fluids"


def test_the_voice_is_given_the_map_and_the_tools():
    names = {f["name"] for f in gemini_declarations()[0]["function_declarations"]}
    assert {"list_units", "open_unit", "open_topic", "search_book", "get_page", "recall_history",
            "add_todo"} <= names
    text = system_instruction(student(), [], book_map=BookTree().map_text(9), memory="Yesterday: sound",
                              today="Saturday 2026-11-28")
    assert "3 Fluids" in text and "Never contradict the map" in text and "open_unit" in text
    assert "Yesterday: sound" in text and '<<<DATA name="memory"' in text and "Raman" not in text
    spoken = system_instruction(student(), [], tools=False, book_map=BookTree().map_text(9))
    assert "3 Fluids" in spoken and "open_unit" not in spoken


def test_reminders_made_by_voice_are_really_saved(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.helpers import sign_up

    client = sign_up(TestClient(create_app(settings)))
    me = client.get("/api/me").json()
    kid = NS(id=(me.get("profile") or me)["id"], klass=9, medium="english")
    tools = Tools(settings, kid)
    added = tools.call("add_todo", {"title": "maths homework", "kind": "homework", "due": "2099-01-02"})
    assert added["added"] is True
    assert tools.call("tick_todo", {"todo_id": added["id"]}) == {"done": True, "id": added["id"]}
    assert tools.call("add_todo", {"title": "x", "kind": "party"})["added"] is False  # said, never claimed
    saved = tools.call("save_note", {"title": "Pressure", "text": "Force on one unit of area."})
    assert saved["saved"] is True
    assert [n["title"] for n in client.get("/api/notes").json()["notes"]] == ["Pressure"]


def message(**content):
    base = dict(input_transcription=None, output_transcription=None, interrupted=False, model_turn=None,
                turn_complete=False)
    return NS(server_content=NS(**{**base, **content}), tool_call=None, usage_metadata=None)


def test_a_looked_up_answer_shows_a_card_and_is_kept_in_history(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.helpers import sign_up

    app = create_app(settings)
    client = sign_up(TestClient(app))
    me = client.get("/api/me").json()
    profile_id = (me.get("profile") or me)["id"]
    kid = NS(id=profile_id, klass=9, medium="english", display_name="Kavya", talk_language="tanglish")
    sent = []

    async def run():
        async def send(m):
            sent.append(m)

        async def lost(reason):
            pass

        voice = GeminiVoice(send, send, settings, kid, lost)
        replies = []

        class Live:
            async def send_tool_response(self, function_responses):
                replies.extend(function_responses)

        voice._session = Live()
        await voice._handle(message(input_transcription=NS(text="unit three sollu")))
        await voice._handle(NS(server_content=None, usage_metadata=None, tool_call=NS(
            function_calls=[NS(id="1", name="open_unit", args={"unit_no": 3})])))
        await voice._handle(message(output_transcription=NS(text="Fluids na liquids um gases um!")))
        await voice._handle(message(turn_complete=True))
        voice._session = None
        await voice.close()
        return replies

    replies = asyncio.run(run())
    assert replies[0]["response"]["title"] == "Fluids"
    assert [m["card"]["title"] for m in sent if isinstance(m, dict) and m.get("type") == "talk.card"] \
        == ["Unit 3: Fluids"]
    conn = db.connect(settings.db_file)
    try:
        store = HistoryStore(conn)
        session = store.sessions(profile_id, limit=1)[0]
        turns = store.turns(session["id"])
    finally:
        conn.close()
    assert [t["role"] for t in turns] == ["student", "thunai"]
    assert "unit three" in turns[0]["text"] and "Fluids" in turns[1]["text"]
    assert "unit_no" in str(turns[1].get("meta"))


def end_call():
    return NS(server_content=None, usage_metadata=None,
              tool_call=NS(function_calls=[NS(id="e1", name="end_session", args={})]))


def run_chat(settings, messages, then=None):
    sent, asked = [], []

    async def go():
        async def send(m):
            sent.append(m)

        async def lost(reason):
            pass

        kid = NS(id=None, klass=9, medium="english", display_name="Kavya", talk_language="tanglish")
        voice = GeminiVoice(send, send, settings, kid, lost)

        class Live:
            async def send_realtime_input(self, **kw):
                asked.append(kw)

            async def send_tool_response(self, function_responses):
                asked.append({"tool": function_responses[0]["name"]})

        voice._session = Live()
        for m in messages:
            await voice._handle(m)
        if then:
            await then(voice)
        return voice

    return asyncio.run(go()), sent, asked


@pytest.mark.parametrize("said", ["Super Kavya, inniku fluids paathom! Naalaikku paakkalaam.",
                                  "Welcome, Kavya! Thanks for the chat, see you soon.",
                                  "Seri Kavya, apram paakkalaam!"])
def test_a_goodbye_ends_the_session_after_one_line_and_stops_listening(settings, said):
    async def audio_after(voice):
        await voice.send_audio(b"\x01\x00" * 160)  # nothing is listened to any more

    voice, sent, asked = run_chat(settings, [
        message(input_transcription=NS(text="bye")), end_call(),
        message(output_transcription=NS(text=said)), message(turn_complete=True)], audio_after)
    types = [m["type"] for m in sent if isinstance(m, dict)]
    assert types.count("session.ended") == 1 and types.index("session.ended") > types.index("caption")
    assert voice.closed and voice.tools.ending
    assert {"tool": "end_session"} in asked and not [a for a in asked if "audio" in a]


def test_a_reply_that_was_cut_off_is_stored_as_cut_not_as_a_whole_turn(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.helpers import sign_up

    client = sign_up(TestClient(create_app(settings)))
    me = client.get("/api/me").json()
    kid = NS(id=(me.get("profile") or me)["id"], klass=9, medium="english", display_name="Kavya",
             talk_language="tanglish")

    async def go():
        async def send(m):
            pass

        voice = GeminiVoice(send, send, settings, kid, send)
        for m in (message(input_transcription=NS(text="what is length")),
                  message(output_transcription=NS(text="Semma! Appo namma length conversions pathi oru")),
                  message(interrupted=True)):
            await voice._handle(m)
        await voice.close()

    asyncio.run(go())
    import time

    time.sleep(0.5)
    sid = client.get("/api/sessions").json()["sessions"][0]["id"]
    turns = client.get(f"/api/sessions/{sid}").json()["turns"]
    thunai = [t for t in turns if t["role"] == "thunai"][0]
    assert thunai["text"].endswith(" …")  # marked as cut, so it never reads as a finished sentence


def test_a_topic_switch_is_not_an_end(settings):
    voice, sent, _asked = run_chat(settings, [
        message(input_transcription=NS(text="bye-bye to this topic, next one")),
        message(output_transcription=NS(text="Sari, next topic: Pressure.")), message(turn_complete=True)])
    assert not voice.closed and not voice.tools.ending
    assert "session.ended" not in [m.get("type") for m in sent if isinstance(m, dict)]


def test_the_goodbye_is_summarised_in_the_history(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.helpers import sign_up

    client = sign_up(TestClient(create_app(settings)))
    me = client.get("/api/me").json()
    kid = NS(id=(me.get("profile") or me)["id"], klass=9, medium="english", display_name="Kavya",
             talk_language="tanglish")

    async def go():
        async def send(m):
            pass

        voice = GeminiVoice(send, send, settings, kid, send)
        for m in (message(input_transcription=NS(text="thanks, that is all")), end_call(),
                  message(output_transcription=NS(text="Bye Kavya, we did pressure today!")),
                  message(turn_complete=True)):
            await voice._handle(m)
        return voice

    voice = asyncio.run(go())
    assert voice.closed
    import time

    time.sleep(0.5)  # the summary is written in the background
    row = client.get("/api/sessions").json()["sessions"][0]
    assert row["live"] is False and row["turns"] == 2


def test_the_spoken_reply_is_kept_with_its_turn_and_a_chat_can_be_continued(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.helpers import ORIGIN, sign_up

    client = sign_up(TestClient(create_app(settings)))
    me = client.get("/api/me").json()
    kid = NS(id=(me.get("profile") or me)["id"], klass=9, medium="english", display_name="Kavya",
             talk_language="tanglish")

    async def talk(messages):
        async def send(m):
            pass

        voice = GeminiVoice(send, send, settings, kid, send)
        for m in messages:
            await voice._handle(m)
        await voice.close()

    spoken = NS(inline_data=NS(data=b"\x01\x00" * 24000))
    asyncio.run(talk([message(input_transcription=NS(text="pressure na enna")),
                      message(output_transcription=NS(text="Pressure-na force per area.")),
                      message(model_turn=NS(parts=[spoken])), message(turn_complete=True)]))
    session = client.get("/api/sessions").json()["sessions"][0]
    turns = client.get(f"/api/sessions/{session['id']}").json()["turns"]
    assert turns[-1]["audio"], turns[-1]
    assert client.post(f"/api/sessions/{session['id']}/resume", json={}, headers=ORIGIN).status_code == 200
    again = GeminiVoice(None, None, settings, kid, None)
    text = again.config()["system_instruction"]
    assert "The chat they are continuing" in text and "pressure na enna" in text and again._continuing


def test_a_growing_reply_has_one_id_for_its_words_and_sound_and_is_stored_once(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.helpers import sign_up

    client = sign_up(TestClient(create_app(settings)))
    me = client.get("/api/me").json()
    profile_id = (me.get("profile") or me)["id"]
    kid = NS(id=profile_id, klass=9, medium="english", display_name="Kavya", talk_language="tanglish")
    sent = []

    def sound():
        return NS(parts=[NS(inline_data=NS(data=bytes(4)))])

    async def go():
        async def send(m):
            sent.append(m)

        voice = GeminiVoice(send, send, settings, kid, send)
        for m in (message(input_transcription=NS(text="pressure na enna")),
                  message(output_transcription=NS(text="Ok Kavya, ")),  # words before the first sound
                  message(model_turn=sound()),
                  message(output_transcription=NS(text="pressure paakalaam.")), message(model_turn=sound()),
                  message(turn_complete=True),
                  message(output_transcription=NS(text="Next line.")), message(model_turn=sound()),
                  message(turn_complete=True)):
            await voice._handle(m)
        await voice.close()

    asyncio.run(go())
    said = [m for m in sent if isinstance(m, dict)]
    captions = [(m["id"], m["text"]) for m in said if m.get("type") == "caption" and m.get("kind") == "app"]
    starts = [m["id"] for m in said if m.get("type") == "tts.start"]
    first, second = starts
    assert first != second
    assert captions == [(first, "Ok Kavya,"), (first, "Ok Kavya, pressure paakalaam."), (second, "Next line.")]
    assert [m["id"] for m in said if m.get("type") == "tts.end"] == [first, second]
    conn = db.connect(settings.db_file)
    try:
        store = HistoryStore(conn)
        turns = store.turns(store.sessions(profile_id, limit=1)[0]["id"])
    finally:
        conn.close()
    kept = " | ".join(t["text"] for t in turns if t["role"] == "thunai")
    assert kept.count("Ok Kavya") == 1 and kept.count("pressure paakalaam") == 1
