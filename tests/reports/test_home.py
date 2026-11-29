"""Home page numbers come from real rows only: recent units per subject and the simple charts."""

import time

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import ROOT, load_settings
from app.history.memory import TalkMemory
from app.main import create_app
from app.progress.store import ProgressStore

from ..helpers import sign_up


@pytest.fixture
def student(tmp_path):
    settings = load_settings({"DATA_DIR": str(ROOT / "data"), "DB_PATH": str(tmp_path / "app.db"),
                              "LOG_DIR": str(tmp_path / "logs")})
    client = sign_up(TestClient(create_app(settings)))  # class 8
    me = client.get("/api/me").json()
    return client, (me.get("profile") or me)["id"], settings


def test_signed_out_gets_nothing(student):
    client, _pid, _s = student
    client.cookies.clear()
    assert client.get("/api/progress/charts").status_code == 401
    assert client.get("/api/progress/subjects").status_code == 401


def test_a_new_student_sees_start_here_and_zeroes(student):
    client, _pid, _s = student
    subjects = {c["subject"]: c for c in client.get("/api/progress/subjects").json()["subjects"]}
    science = subjects["science"]
    assert science["available"] and science["units_total"] == 23 and science["recent"] == []
    assert [u["unit_no"] for u in science["start_here"]] == [1, 2] and science["start_here"][0]["topic_id"]
    assert subjects["maths"]["available"] is False and subjects["maths"]["start_here"] == []
    got = client.get("/api/progress/charts").json()
    assert len(got["week"]) == 7 and got["week"][-1]["is_today"] and got["week_minutes_total"] == 0
    assert got["mastery"] == {"strong": 0, "getting_there": 0, "needs_practice": 0}
    assert len(got["weekly"]) == 6 and all(w["explained"] == 0 for w in got["weekly"])


def test_lessons_and_chats_show_as_the_most_recent_units(student):
    client, pid, settings = student
    now = time.time()
    conn = db.connect(settings.db_file)
    try:
        store = ProgressStore(conn)
        lesson = store.start_session(pid, "c8-1.2", "lesson", now=now - 3600)
        store.record_idea(lesson, "c8-1.2-i1", "covered", "said it", now=now - 3500)
        store.record_idea(lesson, "c8-1.2-i2", "missing", None, now=now - 3400)
        store.end_session(lesson, now=now - 3000)
        conn.commit()
    finally:
        conn.close()
    from types import SimpleNamespace as NS

    TalkMemory(settings, NS(id=pid)).note("what is force", "A push or a pull.",
                                          {"book": [{"class": 8, "unit_no": 2, "topic_id": "c8-2.1", "page": 14}]})
    science = client.get("/api/progress/subjects").json()["subjects"][0]
    assert [u["unit_no"] for u in science["recent"]] == [2, 1] and science["start_here"] == []
    assert science["units_touched"] == 2 and science["recent"][1]["topic_id"] == "c8-1.2"
    got = client.get("/api/progress/charts").json()
    assert got["week_minutes_total"] == 10
    assert got["subjects"][0]["explained"] <= got["subjects"][0]["total"] and got["subjects"][0]["total"] > 100
    assert got["mastery"]["strong"] + got["mastery"]["getting_there"] + got["mastery"]["needs_practice"] == 2
    assert got["weekly"][-1]["explained"] == 1
    assert got["buckets"]["needs_practice"] or got["buckets"]["getting_there"]
