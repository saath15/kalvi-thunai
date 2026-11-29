"""To-dos, Study Coach, Notes, settings fields and parent controls. Temp databases, placeholder
topics only."""

import json
import time
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.config import load_settings
from app.main import create_app
from app.pages import store as S
from app.progress.store import ProgressStore
from app.security.ratelimit import default_limiter

from ..helpers import ORIGIN, sign_up


def _topic(tid, page):
    return {"id": tid, "title_en": f"Title {tid}", "title_ta": f"தலைப்பு {tid}", "class": 8,
            "medium": "en", "chapter": 1, "page": page,
            "key_ideas": [{"id": f"{tid}-i{k}", "en": f"Idea {tid}-{k}", "ta": "கருத்து",
                           "probe_ta": "?", "terms": ["x"], "page": page + k} for k in (1, 2, 3, 4)]}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    default_limiter.reset()
    data = tmp_path / "data"
    data.mkdir()
    (data / "topics.json").write_text(json.dumps({"topics": [_topic("t1", 10), _topic("t2", 20),
                                                             _topic("t3", 30)]}), encoding="utf-8")
    return create_app(load_settings({"DATA_DIR": str(data), "LOG_DIR": str(tmp_path / "logs"),
                                     "DB_PATH": str(tmp_path / "state" / "app.db")}))


@pytest.fixture
def two(app):
    a = sign_up(TestClient(app), username="childa")
    b = sign_up(TestClient(app), username="childb")
    return a, b, a.get("/api/me").json()["id"], b.get("/api/me").json()["id"]


@pytest.fixture
def conn(app):
    c = dbmod.connect(app.state.settings.db_file)
    yield c
    c.close()


def iso(days=0):
    return (S.today() + timedelta(days=days)).isoformat()


# ---- to-dos ---------------------------------------------------------------------------------

def test_todo_add_tick_patch_delete_and_ownership(two):
    a, b, *_ = two
    r = a.post("/api/todos", json={"kind": "homework", "title": "Exercise 3, call 9876543210",
                                   "due": iso(1), "time": "18:30", "topic_id": "t1"}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    item = r.json()
    assert item["title"] == "Exercise 3, call [phone]" and item["done"] is False and item["source"] == "student"
    tid = item["id"]
    assert a.patch(f"/api/todos/{tid}", json={"done": True}, headers=ORIGIN).json()["done"] is True
    assert a.patch(f"/api/todos/{tid}", json={"title": "Exercise 4", "due": None},
                   headers=ORIGIN).json()["title"] == "Exercise 4"
    # another student never sees or changes it
    assert b.patch(f"/api/todos/{tid}", json={"done": False}, headers=ORIGIN).status_code == 404
    assert b.delete(f"/api/todos/{tid}", headers=ORIGIN).status_code == 404
    assert b.get("/api/todos").json()["items"] == []
    assert a.delete(f"/api/todos/{tid}", headers=ORIGIN).json() == {"deleted": tid}


@pytest.mark.parametrize("body", [{"kind": "exam", "title": "Test"},                  # exam needs a date
                                  {"kind": "homework", "title": "x", "due": "29-11-2026"},
                                  {"kind": "homework", "title": "x", "due": "2026-02-30"},
                                  {"kind": "homework", "title": "x", "time": "25:00"},
                                  {"kind": "chores", "title": "x"},
                                  {"kind": "own", "title": ""}])
def test_bad_todos_are_422(two, body):
    a, *_ = two
    assert a.post("/api/todos", json=body, headers=ORIGIN).status_code == 422


def test_todo_window_revisits_and_checkins(two, conn):
    a, _b, ida, _ = two
    now = time.time()
    a.post("/api/todos", json={"kind": "own", "title": "Inside", "due": iso(2)}, headers=ORIGIN)
    a.post("/api/todos", json={"kind": "own", "title": "Outside", "due": iso(20)}, headers=ORIGIN)
    a.post("/api/todos", json={"kind": "own", "title": "Undated"}, headers=ORIGIN)
    ps = ProgressStore(conn)
    sid = ps.start_session(ida, "t1", now=now - 3 * 86400 - 600)
    ps.record_idea(sid, "t1-i1", "covered", now=now - 3 * 86400 - 300)
    ps.end_session(sid, now=now - 3 * 86400)
    ps.schedule_revisits(ida, "t1", now=now - 3 * 86400 - 600)  # the 3-day revisit is due now
    body = a.get("/api/todos", params={"from": iso(-5), "days": 10}).json()
    titles = [i["title"] for i in body["items"]]
    assert "Inside" in titles and "Undated" in titles and "Outside" not in titles
    rev = next(i for i in body["items"] if i["source"] == "revisit")
    assert rev["kind"] == "revision" and rev["title"] == "தலைப்பு t1" and rev["id"] < 0
    assert body["checkins"] == [{"date": S._day(now - 3 * 86400 - 600).isoformat(), "minutes": 10,
                                 "sessions": 1, "ideas_covered": 1}]
    # a revisit can only be marked done, and done completes it in the progress store
    assert a.patch(f"/api/todos/{rev['id']}", json={"title": "x"}, headers=ORIGIN).status_code == 422
    assert a.patch(f"/api/todos/{rev['id']}", json={"done": True}, headers=ORIGIN).json()["done"] is True
    assert ps.due_revisits(ida) == []


def test_voice_tool_functions(conn, two):
    _a, _b, ida, _ = two
    item = S.add_todo(conn, ida, kind="own", title="Read page 42")
    assert S.tick_todo(conn, ida, item["id"])["done"] is True
    assert [i["title"] for i in S.list_todos(conn, ida, days=7)["items"]] == []  # done and undated
    with pytest.raises(S.PagesError):
        S.tick_todo(conn, ida + 1000, item["id"])


# ---- coach ----------------------------------------------------------------------------------

def test_coach_with_no_data_has_the_next_topic_only(two):
    a, *_ = two
    body = a.get("/api/coach").json()
    assert body["next_test"] is None and len(body["week"]) == 7
    first = body["week"][0]["items"]
    assert [(i["kind"], i["topic_id"], i["reason"]) for i in first] == [("new", "t1", "next_in_book")]
    assert body["this_week"] == {"minutes": 0, "sessions": 0, "ideas_covered": 0, "goal_minutes": None}


def test_coach_plan_from_real_data(two, conn, app):
    a, _b, ida, _ = two
    now = time.time()
    ps = ProgressStore(conn)
    sid = ps.start_session(ida, "t1", now=now - 3 * 86400 - 600)
    for i, st in ((1, "missing"), (2, "missing"), (3, "covered"), (4, "missing")):
        ps.record_idea(sid, f"t1-i{i}", st, now=now - 3 * 86400 - 300)
    ps.end_session(sid, now=now - 3 * 86400)
    ps.schedule_revisits(ida, "t1", now=now - 3 * 86400 - 600)
    a.post("/api/todos", json={"kind": "exam", "title": "Unit test", "due": iso(3), "topic_id": "t2"},
           headers=ORIGIN)
    parent = TestClient(app)
    parent.post("/api/family/verify-pin", json={"pin": "9051"}, headers=ORIGIN)
    assert parent.patch("/api/family/settings", json={"daily_minutes": 30}, headers=ORIGIN).json() == \
        {"daily_minutes": 30, "weekly_report": True}
    body = a.get("/api/coach").json()
    assert body["next_test"]["title"] == "Unit test" and body["next_test"]["days_left"] == 3
    assert body["next_test"]["topics"] == ["t2"]
    items = [i for d in body["week"] for i in d["items"]]
    assert all(len(d["items"]) <= 3 for d in body["week"])
    assert items[0]["reason"] == "revisit_due" and items[0]["topic_id"] == "t1"
    test_item = next(i for i in items if i["reason"] == "test_topic")
    test_day = next(d["date"] for d in body["week"] if test_item in d["items"])
    assert test_day < iso(3)  # before the test
    weak = [i for i in items if i["reason"] == "weak_idea"]
    assert {i["idea_id"] for i in weak} == {"t1-i1", "t1-i2", "t1-i4"}
    assert weak[0]["idea_en"].startswith("Idea t1-") and weak[0]["page"] in (11, 12, 14)
    assert body["this_week"]["goal_minutes"] == 210


# ---- notes ----------------------------------------------------------------------------------

CARD = {"title": "Placeholder", "short_answer": "Placeholder answer.", "level": 1, "language": "tamil",
        "sources": [{"kind": "book", "page": 42, "chunk_id": "c-1"}]}


def test_notes_save_search_delete_and_isolation(two):
    a, b, *_ = two
    r = a.post("/api/notes", json={"title": "Saved card", "card": CARD, "source": "doubt", "page": 42},
               headers=ORIGIN)
    assert r.status_code == 201, r.text
    assert r.json()["card"]["short_answer"] == "Placeholder answer."
    a.post("/api/notes", json={"title": "Own note", "text": "mail me at kid@example.com", "source": "own"},
           headers=ORIGIN)
    notes = a.get("/api/notes").json()["notes"]
    assert [n["title"] for n in notes] == ["Own note", "Saved card"]
    assert "kid@example.com" not in json.dumps(notes)
    assert [n["title"] for n in a.get("/api/notes", params={"q": "Placeholder answer"}).json()["notes"]] == ["Saved card"]
    assert b.get("/api/notes").json()["notes"] == []
    assert b.delete(f"/api/notes/{notes[0]['id']}", headers=ORIGIN).status_code == 404
    assert a.post("/api/notes", json={"title": "Bad", "card": {"level": 9}, "source": "doubt"},
                  headers=ORIGIN).status_code == 422
    assert a.post("/api/notes", json={"title": "Empty", "source": "own"}, headers=ORIGIN).status_code == 422
    assert a.request("DELETE", "/api/notes", json={}, headers=ORIGIN).status_code == 422
    assert a.request("DELETE", "/api/notes", json={"confirm": True}, headers=ORIGIN).json() == {"deleted": 2}


def test_note_links_only_to_own_history(two, conn):
    from app.history.store import HistoryStore
    a, _b, _ida, idb = two
    other = HistoryStore(conn).start_session(idb, "doubt")
    r = a.post("/api/notes", json={"title": "x", "text": "y", "source": "own",
                                   "history_session_id": other}, headers=ORIGIN)
    assert r.json()["history_session_id"] is None


# ---- settings -------------------------------------------------------------------------------

def test_me_display_settings(two):
    a, *_ = two
    me = a.get("/api/me").json()
    assert (me["talk_style"], me["start_language"], me["captions"], me["text_size"]) == \
        ("friend", "auto", True, "normal")
    me = a.patch("/api/me", json={"talk_style": "teacher", "start_language": "tamil", "captions": False,
                                  "text_size": "larger"}, headers=ORIGIN).json()
    assert (me["talk_style"], me["start_language"], me["captions"], me["text_size"]) == \
        ("teacher", "tamil", False, "larger")
    assert a.patch("/api/me", json={"text_size": "huge"}, headers=ORIGIN).status_code == 422


def test_family_settings_need_the_parent(two, app):
    a, *_ = two
    assert a.get("/api/family/settings").status_code == 403
    assert a.patch("/api/family/settings", json={"daily_minutes": 30}, headers=ORIGIN).status_code == 403
    parent = TestClient(app)
    parent.post("/api/family/verify-pin", json={"pin": "9051"}, headers=ORIGIN)
    assert parent.get("/api/family/settings").json() == {"daily_minutes": None, "weekly_report": True}
    assert parent.patch("/api/family/settings", json={"daily_minutes": 5}, headers=ORIGIN).status_code == 422
    assert parent.patch("/api/family/settings", json={"weekly_report": False},
                        headers=ORIGIN).json()["weekly_report"] is False


def test_pages_need_a_session(app):
    c = TestClient(app)
    for path in ("/api/todos", "/api/coach", "/api/notes"):
        assert c.get(path).status_code == 401
