"""History and memory: temp databases, placeholder text only."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.config import load_settings
from app.explain.api import get_ladder_factory, reset_ladders
from app.explain.ladder import Ladder
from app.history.memory import TalkMemory, recall_text
from app.history.store import HistoryStore
from app.main import create_app
from app.security.ratelimit import default_limiter

from ..explain.conftest import OK, FakeLLM, FakeRetriever, jl, sci
from ..helpers import ORIGIN, sign_up

DAY = 86400.0
NOW = 1_800_000_000.0  # a fixed instant (IST evening)


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    default_limiter.reset()
    reset_ladders()
    return create_app(load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
                                     "DB_PATH": str(tmp_path / "state" / "app.db")}))


@pytest.fixture
def two(app):
    """Two children of one family, each with their own signed-in client."""
    a = sign_up(TestClient(app), username="childa")
    b = sign_up(TestClient(app), username="childb")
    ida, idb = a.get("/api/me").json()["id"], b.get("/api/me").json()["id"]
    return a, b, ida, idb


@pytest.fixture
def conn(app):
    c = dbmod.connect(app.state.settings.db_file)
    yield c
    c.close()


def test_turns_are_redacted_and_searchable_in_tamil_and_english(two, conn):
    _a, _b, ida, _ = two
    h = HistoryStore(conn)
    sid = h.start_session(ida, "talk", now=NOW)
    h.add_turn(sid, "student", "call me on 9876543210 or kid@example.com about ஒளிச்சேர்க்கை", now=NOW)
    h.add_turn(sid, "thunai", "Placeholder reply about zorbs", now=NOW + 1)
    turns = h.turns(sid)
    assert "9876543210" not in turns[0]["text"] and "kid@example.com" not in turns[0]["text"]
    assert [r["session_id"] for r in h.search(ida, "ஒளிச்சேர்")] == [sid]
    assert [r["session_id"] for r in h.search(ida, "zorbs")] == [sid]
    assert h.search(ida, "9876") == []  # redacted text was never indexed
    assert h.search(ida, "ab") == []      # under 3 letters: no query


def test_end_session_summary_followups_and_fallback(two, conn):
    _a, _b, ida, _ = two
    h = HistoryStore(conn)
    sid = h.start_session(ida, "lesson", topic_id="t-1", now=NOW)
    h.add_turn(sid, "student", "first line from the student", now=NOW)
    out = h.end_session(sid, summarize=lambda t: {"summary": "Placeholder summary",
                                                  "followups": ["come back to x", "", "y", "z", "w"]})
    assert out == {"summary": "Placeholder summary", "followups": ["come back to x", "y", "z"],
                   "title": "first line from the student"}
    sid2 = h.start_session(ida, "talk", now=NOW)
    h.add_turn(sid2, "student", "the student's own words", now=NOW)
    out = h.end_session(sid2, summarize=lambda t: 1 / 0)  # the summary call failing
    assert out["summary"] == "the student's own words"
    empty = h.start_session(ida, "talk", now=NOW)
    h.end_session(empty)
    assert h.session(ida, empty) is None  # nothing said: nothing kept
    assert [r["session_id"] for r in h.search(ida, "Placeholder summary")] == [sid]


def test_memory_brief_is_short_and_has_summaries_followups_and_weak_ideas(two, conn):
    _a, _b, ida, _ = two
    h = HistoryStore(conn)
    for i in range(8):
        sid = h.start_session(ida, "lesson", now=NOW - (8 - i) * 3600)
        h.add_turn(sid, "student", f"line {i}", now=NOW)
        h.end_session(sid, summarize=lambda t, i=i: {"summary": f"summary {i} " + "x" * 150,
                                                     "followups": [f"follow {i}"]})
    brief = h.memory_brief(ida, weak=["Idea A", "Idea B"], now=NOW)
    assert len(brief) <= 900
    assert "summary 7" in brief and "summary 2" not in brief  # the last 5 only
    assert "today (lesson)" in brief


def test_recall_yesterday_never_says_it_does_not_remember(two, conn):
    _a, _b, ida, _ = two
    prof = {"id": ida, "talk_language": "tanglish"}
    first = recall_text(conn, prof, "yesterday", now=NOW)
    assert first["text"].startswith("இதுதான் நம்ம first session")
    h = HistoryStore(conn)
    sid = h.start_session(ida, "lesson", now=NOW - DAY)
    h.add_turn(sid, "student", "x", now=NOW - DAY)
    h.end_session(sid, summarize=lambda t: {"summary": "Placeholder topic one"})
    r = recall_text(conn, prof, "yesterday", now=NOW)
    assert r["text"] == "நேத்து நாம படிச்சது: Placeholder topic one." and len(r["sessions"]) == 1
    r = recall_text(conn, prof, "today", now=NOW)
    assert "Placeholder topic one" in r["text"] and "எதுவும் படிக்கல" in r["text"]
    for bad in ("don't remember", "theriyala", "நினைவில்லை"):
        assert bad not in r["text"]


def test_api_scoped_to_the_signed_in_student(two, conn):
    a, b, ida, idb = two
    h = HistoryStore(conn)
    sa = h.start_session(ida, "doubt")
    h.add_turn(sa, "student", "placeholder question alpha")
    h.end_session(sa)
    sb = h.start_session(idb, "doubt")
    h.add_turn(sb, "student", "placeholder question beta")
    h.end_session(sb)
    lst = a.get("/api/history").json()["sessions"]
    assert [s["id"] for s in lst] == [sa] and lst[0]["turns"] == 1
    assert a.get(f"/api/history/{sb}").status_code == 404
    assert a.delete(f"/api/history/{sb}", headers=ORIGIN).status_code == 404
    assert a.get("/api/history/search", params={"q": "beta"}).json()["results"] == []
    assert a.get("/api/history/search", params={"q": "alpha"}).json()["results"][0]["session_id"] == sa
    assert a.get(f"/api/history/{sa}").json()["turns"][0]["text"] == "placeholder question alpha"
    assert b.get(f"/api/history/{sb}").status_code == 200
    # delete one, then clear all (needs confirm)
    assert a.delete(f"/api/history/{sa}", headers=ORIGIN).json() == {"deleted": sa}
    assert b.request("DELETE", "/api/history", json={}, headers=ORIGIN).status_code == 422
    assert b.request("DELETE", "/api/history", json={"confirm": True}, headers=ORIGIN).json() == {"deleted": 1}
    assert conn.execute("SELECT COUNT(*) FROM history_fts").fetchone()[0] == 0


def test_history_needs_a_session(app):
    c = TestClient(app)
    for path in ("/api/history", "/api/history/1", "/api/history/recall"):
        assert c.get(path).status_code == 401


def test_parent_view_needs_the_pin_and_shows_summaries_only(two, conn, app):
    a, _b, ida, _ = two
    h = HistoryStore(conn)
    sid = h.start_session(ida, "talk")
    h.add_turn(sid, "student", "private placeholder words")
    h.end_session(sid, summarize=lambda t: {"summary": "Placeholder summary"})
    assert a.get("/api/family/history", params={"profile_id": ida}).status_code == 403
    parent = TestClient(app)
    assert parent.post("/api/family/verify-pin", json={"pin": "9051"}, headers=ORIGIN).status_code == 200
    body = parent.get("/api/family/history", params={"profile_id": ida}).json()
    assert body["sessions"][0]["summary"] == "Placeholder summary"
    assert "private placeholder words" not in json.dumps(body) and "turns" not in body["sessions"][0]
    assert parent.get("/api/family/history", params={"profile_id": 9999}).status_code == 404


def test_history_goes_with_the_profile(two, conn, app):
    a, _b, ida, _ = two
    h = HistoryStore(conn)
    sid = h.start_session(ida, "talk")
    h.add_turn(sid, "student", "placeholder words")
    parent = TestClient(app)
    res = parent.request("DELETE", f"/api/profiles/{ida}", json={"confirm": True, "parent_pin": "9051"},
                         headers=ORIGIN)
    assert res.status_code == 200, res.text
    assert conn.execute("SELECT COUNT(*) FROM history_sessions").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM history_turns").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM history_fts WHERE profile_id = ?", (ida,)).fetchone()[0] == 0


def test_twelve_month_retention(two, conn):
    _a, _b, ida, _ = two
    h = HistoryStore(conn)
    old = h.start_session(ida, "talk", now=NOW - 400 * DAY)
    new = h.start_session(ida, "talk", now=NOW - 10 * DAY)
    assert h.prune(now=NOW) == 1
    assert h.session(ida, old) is None and h.session(ida, new) is not None


def test_explain_records_a_doubt_session(two, app):
    a, _b, ida, _ = two
    good = sci("ஜோர்ப் ஏழு ப்ளிப்.", ("the zorb unit holds seven blips", "chunk-a"))
    llm = FakeLLM(jl(OK, good, {"t": "check", "text": "?"}))
    app.dependency_overrides[get_ladder_factory] = lambda: (lambda p: Ladder(p, retriever=FakeRetriever(), llm=llm))
    assert a.post("/api/explain", json={"question": "zorb eppadi?"}, headers=ORIGIN).status_code == 200
    lst = a.get("/api/history", params={"kind": "doubt"}).json()["sessions"]
    assert lst[0]["summary"] == "zorb eppadi?" and lst[0]["turns"] == 2


def test_talk_memory_notes_turns_and_builds_the_brief(two, app):
    _a, _b, ida, _ = two
    mem = TalkMemory(app.state.settings, {"id": ida}, summarize=lambda t: {"summary": "Placeholder chat",
                                                                           "followups": ["revisit zorbs"]})
    mem.note("placeholder student line", "placeholder reply",
             {"book": [{"topic_id": "t-1", "unit_no": 3, "page": 30}], "card": {"title": "T"}})
    mem.note("second line", "second reply")
    mem.note("third line", "third reply")
    mem.close(background=False)
    mem.ttl_s = 0
    brief = mem.brief()
    assert "Placeholder chat" in brief and "revisit zorbs" in brief
    conn = dbmod.connect(app.state.settings.db_file)
    try:
        assert len(HistoryStore(conn).sessions(ida)[0]["followups"]) == 1
        s = HistoryStore(conn).sessions(ida)[0]
        assert s["turns"] == 6
        turns = HistoryStore(conn).session(ida, s["id"])["turns"]
        assert turns[1]["meta"] == {"book": [{"topic_id": "t-1", "unit_no": 3, "page": 30}],
                                    "card": {"title": "T"}}
        assert turns[0]["meta"] is None
    finally:
        conn.close()


def test_talk_prompt_carries_the_memory_brief_as_data(app):
    from types import SimpleNamespace

    from app.voice.talk import Talk
    prof = SimpleNamespace(id=None, display_name="Test", klass=8, medium="english", talk_language="tanglish")
    talk = Talk(SimpleNamespace(), app.state.settings, prof, stream=lambda *a, **k: iter(()), tools=object())
    assert "MEMORY" not in talk._messages("hello", [], [])[0]["content"]
    talk._brief = "- yesterday (lesson): Placeholder summary"
    system = talk._messages("naan nethu enna padichen?", [], [])[0]["content"]
    assert "Placeholder summary" in system and '<<<DATA name="memory"' in system
    assert "never say you do not remember" in system


def test_short_talk_is_summed_up_without_a_model_call(two, app):
    _a, _b, ida, _ = two
    calls = []
    mem = TalkMemory(app.state.settings, {"id": ida}, summarize=lambda t: calls.append(1) or {})
    mem.note("only one placeholder question", "reply")
    mem.close(background=False)
    conn = dbmod.connect(app.state.settings.db_file)
    try:
        assert calls == [] and HistoryStore(conn).sessions(ida)[0]["summary"] == "only one placeholder question"
    finally:
        conn.close()


def test_explain_history_keeps_the_card_and_book_node(two, app):
    a, _b, ida, _ = two
    good = sci("ஜோர்ப் ஏழு ப்ளிப்.", ("the zorb unit holds seven blips", "chunk-a"))
    llm = FakeLLM(jl(OK, good, {"t": "check", "text": "?"}))
    app.dependency_overrides[get_ladder_factory] = lambda: (lambda p: Ladder(p, retriever=FakeRetriever(), llm=llm))
    a.post("/api/explain", json={"question": "zorb?"}, headers=ORIGIN)
    sid = a.get("/api/history").json()["sessions"][0]["id"]
    meta = a.get(f"/api/history/{sid}").json()["turns"][1]["meta"]
    assert meta["card"]["short_answer"] == good["text"]
    assert meta["book"] == [{"topic_id": "topic-1", "page": 42, "chunk_id": "chunk-a"}]
