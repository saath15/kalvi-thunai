"""Sessions (history as chats): titles, chips, pin and rename, idle split, resume and new,
reply audio, live polling, isolation. Temp databases, placeholder text."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.config import load_settings
from app.history import sessions as S
from app.history.memory import TalkMemory
from app.history.store import HistoryStore
from app.main import create_app
from app.progress.store import ProgressStore
from app.security.ratelimit import default_limiter

from ..helpers import ORIGIN, sign_up


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    default_limiter.reset()
    data = tmp_path / "data"
    data.mkdir()
    (data / "topics.json").write_text(json.dumps({"topics": [{
        "id": "c8-11.5", "title_en": "Acid rain", "title_ta": "அமில மழை", "class": 8, "medium": "en",
        "chapter": 11, "chapter_title": "Air", "page": 120,
        "key_ideas": [{"id": "c8-11.5-i1", "en": "Placeholder idea", "ta": "கருத்து", "probe_ta": "?",
                       "terms": ["x"], "page": 120}]}]}), encoding="utf-8")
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


def mem(app, pid, **kw):
    return TalkMemory(app.state.settings, {"id": pid}, summarize=kw.get("summarize"))


NODE = {"book": [{"topic_id": "c8-11.5", "unit_no": 11, "page": 120}]}


def test_auto_title_units_and_detail(two, app, conn):
    a, _b, ida, _ = two
    m = TalkMemory(app.state.settings, {"id": ida},
                   summarize=lambda t: {"title": "Acid rain and buildings", "summary": "s", "followups": ["f"]})
    t1 = m.note("acid rain eppadi varudhu", "Placeholder reply one", NODE, via="voice")
    m.note("typed question here", "Placeholder reply two", via="typed")
    m.note("third placeholder line", "reply three")
    ps = ProgressStore(conn)
    sid = ps.start_session(ida, "c8-11.5")
    ps.record_idea(sid, "c8-11.5-i1", "covered")
    m.close(background=False)
    lst = a.get("/api/sessions").json()
    item = lst["sessions"][0]
    assert item["title"] == "Acid rain and buildings" and item["subject"] == "science"
    assert item["units"] == [{"unit_no": 11, "title": None}] and item["turns"] == 6 and item["live"] is False
    detail = a.get(f"/api/sessions/{item['id']}").json()
    assert [t["via"] for t in detail["turns"][:4]] == ["voice", "voice", "typed", "voice"]
    assert detail["turns"][1]["id"] == t1 and detail["turns"][1]["book"] == NODE["book"]
    assert detail["ideas_learned"][0]["idea_en"] == "Placeholder idea"
    assert detail["followups"] == ["f"]


def test_title_falls_back_to_the_first_line_without_a_model(two, app):
    a, _b, ida, _ = two
    m = mem(app, ida)
    m.note("why is the sky blue in the evening", "reply")
    m.close(background=False)
    assert a.get("/api/sessions").json()["sessions"][0]["title"] == "why is the sky blue"


def test_pin_rename_delete_and_isolation(two, app):
    a, b, ida, _ = two
    m = mem(app, ida)
    m.note("first", "reply")
    m.close(background=False)
    sid = a.get("/api/sessions").json()["sessions"][0]["id"]
    assert b.get(f"/api/sessions/{sid}").status_code == 404
    assert b.patch(f"/api/sessions/{sid}", json={"pinned": True}, headers=ORIGIN).status_code == 404
    assert b.delete(f"/api/sessions/{sid}", headers=ORIGIN).status_code == 404
    assert b.post(f"/api/sessions/{sid}/resume", headers=ORIGIN).status_code == 404
    r = a.patch(f"/api/sessions/{sid}", json={"title": "My own name", "pinned": True}, headers=ORIGIN).json()
    assert r["title"] == "My own name" and r["pinned"] is True
    lst = a.get("/api/sessions").json()
    assert [s["id"] for s in lst["pinned"]] == [sid] and lst["sessions"] == []
    assert a.patch(f"/api/sessions/{sid}", json={"title": ""}, headers=ORIGIN).status_code == 422
    assert a.delete(f"/api/sessions/{sid}", headers=ORIGIN).json() == {"deleted": sid}
    assert a.get(f"/api/sessions/{sid}").status_code == 404


def test_renamed_title_is_never_overwritten(two, app, conn):
    a, _b, ida, _ = two
    m = mem(app, ida)
    m.note("first", "reply")
    sid = m.session_id
    a.patch(f"/api/sessions/{sid}", json={"title": "Kept name"}, headers=ORIGIN)
    m.close(background=False)
    assert a.get(f"/api/sessions/{sid}").json()["title"] == "Kept name"


def test_new_session_after_thirty_idle_minutes(two, app, conn):
    _a, _b, ida, _ = two
    m = mem(app, ida)
    m.note("first", "reply")
    first = m.session_id
    conn.execute("UPDATE history_sessions SET last_activity = ? WHERE id = ?", (time.time() - 31 * 60, first))
    conn.commit()
    m.note("after a break", "reply")
    assert m.session_id != first
    # a new connection within 30 minutes continues the running session ("auto")
    m2 = mem(app, ida)
    m2.note("same chat", "reply")
    assert m2.session_id == m.session_id


def test_resume_and_new_on_request(two, app, conn):
    a, _b, ida, _ = two
    m = mem(app, ida)
    m.note("old chat question", "old reply", NODE)
    old = m.session_id
    m.close(background=False)
    assert a.post(f"/api/sessions/{old}/resume", headers=ORIGIN).json() == {"ok": True, "session_id": old}
    ctx = S.resume_context(conn, ida)
    assert ctx["mode"] == "resume" and ctx["session_id"] == old
    assert ctx["turns"] == [{"role": "student", "text": "old chat question"}, {"role": "thunai", "text": "old reply"}]
    assert ctx["book_node"] == NODE["book"][0]
    m2 = mem(app, ida)
    m2.note("continuing", "reply")
    assert m2.session_id == old and S.resume_context(conn, ida) == {"mode": "auto"}
    assert a.get(f"/api/sessions/{old}").json()["live"] is True
    assert a.post("/api/sessions/new", headers=ORIGIN).json() == {"ok": True}
    m3 = mem(app, ida)
    m3.note("fresh", "reply")
    assert m3.session_id != old


def test_reply_audio_saved_served_expired_and_deleted(two, app, conn):
    a, b, ida, _ = two
    m = mem(app, ida)
    turn = m.note("question", "spoken reply")
    pcm = (b"\x01\x00\xff\xff" * 4000)  # 0.5 s of 16 kHz mono (8000 samples)
    saved = m.save_reply_audio(turn, pcm, 16000)
    assert saved["mime"] in ("audio/ogg", "audio/wav") and saved["duration_ms"] == 500
    student_turn = conn.execute("SELECT id FROM history_turns WHERE role = 'student'").fetchone()["id"]
    assert S.save_reply_audio(conn, student_turn, pcm, 16000) is None  # never the child's voice
    sid = m.session_id
    turn_obj = a.get(f"/api/sessions/{sid}").json()["turns"][1]
    assert turn_obj["audio"]["url"] == f"/api/sessions/turns/{turn}/audio"
    res = a.get(turn_obj["audio"]["url"])
    assert res.status_code == 200 and res.headers["content-type"].startswith(saved["mime"])
    assert b.get(turn_obj["audio"]["url"]).status_code == 404
    conn.execute("UPDATE history_audio SET created_at = ?", (time.time() - 31 * 86400,))
    conn.commit()
    assert a.get(turn_obj["audio"]["url"]).status_code == 404
    HistoryStore(conn).prune()
    assert conn.execute("SELECT COUNT(*) FROM history_audio").fetchone()[0] == 0
    turn2 = m.note("again", "spoken again")
    m.save_reply_audio(turn2, pcm, 16000)
    a.delete(f"/api/sessions/{sid}", headers=ORIGIN)
    assert conn.execute("SELECT COUNT(*) FROM history_audio").fetchone()[0] == 0


def test_wav_fallback_is_capped(monkeypatch):
    monkeypatch.setattr(S.shutil, "which", lambda name: None)
    mime, data = S.encode_reply(b"\x00\x01" * 1_000_000, 16000)
    assert mime == "audio/wav" and len(data) <= S.WAV_CAP_BYTES and data[:4] == b"RIFF"


def test_live_polling_and_list_filters(two, app):
    a, _b, ida, _ = two
    m = mem(app, ida)
    first = m.note("live one", "reply one")
    sid = m.session_id
    poll = a.get(f"/api/sessions/{sid}/turns", params={"since": 0}).json()
    assert poll["live"] is True and len(poll["turns"]) == 2
    m.note("live two", "reply two")
    poll = a.get(f"/api/sessions/{sid}/turns", params={"since": first}).json()
    assert [t["text"] for t in poll["turns"]] == ["live two", "reply two"]
    assert [s["id"] for s in a.get("/api/sessions", params={"query": "live"}).json()["sessions"]] == [sid]
    assert a.get("/api/sessions", params={"query": "nothinglikethis"}).json()["sessions"] == []
    assert a.get("/api/sessions", params={"subject": "maths"}).json()["sessions"] == []
    assert a.get("/api/sessions", params={"from": "2999-01-01"}).json()["sessions"] == []
    assert a.get("/api/sessions", params={"from": "bad"}).status_code == 422


def test_cursor_pages(two, app, conn):
    a, _b, ida, _ = two
    h = HistoryStore(conn)
    for i in range(5):
        sid = h.start_session(ida, "talk", now=1_800_000_000 + i)
        h.add_turn(sid, "student", f"line {i}", now=1_800_000_000 + i)
        h.end_session(sid)
    p1 = a.get("/api/sessions", params={"limit": 2}).json()
    p2 = a.get("/api/sessions", params={"limit": 2, "cursor": p1["next_cursor"]}).json()
    p3 = a.get("/api/sessions", params={"limit": 2, "cursor": p2["next_cursor"]}).json()
    titles = [s["title"] for s in p1["sessions"] + p2["sessions"] + p3["sessions"]]
    assert titles == ["line 4", "line 3", "line 2", "line 1", "line 0"] and p3["next_cursor"] is None
    assert a.get("/api/sessions", params={"cursor": "garbage"}).status_code == 422


def test_sessions_need_a_session(app):
    c = TestClient(app)
    for path in ("/api/sessions", "/api/sessions/1", "/api/sessions/1/turns", "/api/sessions/turns/1/audio"):
        assert c.get(path).status_code == 401


def test_a_greeting_never_becomes_the_title():
    from app.history.sessions import auto_title

    turns = [{"role": "student", "text": "Hi."}, {"role": "thunai", "text": "Hello!"},
             {"role": "student", "text": "why does ice float on water"}]
    assert auto_title(None, turns) == "why does ice float on"
    assert auto_title("Hi.", [{"role": "student", "text": "Hi."}]) == "Chat"
    assert auto_title(None, []) == "Chat"
