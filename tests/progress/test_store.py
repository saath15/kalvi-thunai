"""Progress store tests. The tests build their own throwaway profile rows in a temp database;
nothing here is shipped data and no topic or idea content is invented (ids are opaque labels)."""

import sqlite3

import pytest

from app import db
from app.progress import ProgressStore
from app.progress.store import DAY, next_score

T0 = 1_800_000_000.0  # 2027-01-15 08:00 UTC, an arbitrary fixed instant


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "app.db"
    db.migrate(path)
    c = db.connect(path)
    c.execute("INSERT INTO family (id, parent_pin_hash, created_at) VALUES (1, 'x', 't')")
    for pid, name in ((1, "a"), (2, "b")):
        c.execute(
            "INSERT INTO profiles (id, family_id, display_name, username, credential_type, password_hash,"
            " class, school, board, medium, talk_language, avatar, parent_consent, consent_at, created_at,"
            " updated_at) VALUES (?, 1, ?, ?, 'pin', 'h', 6, 's', 'TN_STATE_BOARD', 'tamil', 'tamil', 'leaf',"
            " 1, 't', 't', 't')", (pid, name, name))
    c.commit()
    return c


@pytest.fixture
def store(conn):
    return ProgressStore(conn)


def test_migration_is_the_latest_and_idempotent(tmp_path):
    path = tmp_path / "again.db"
    assert db.migrate(path) == db.SCHEMA_VERSION
    assert db.migrate(path) == db.SCHEMA_VERSION  # a second run changes nothing
    tables = {r[0] for r in sqlite3.connect(path).execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"lesson_sessions", "idea_results", "mastery", "revisits", "gaps"} <= tables


def test_mastery_moves_gently_and_never_shames():
    assert next_score(0.0, "covered") == 0.5
    assert next_score(0.5, "covered") == 0.75
    assert next_score(0.0, "partly") == pytest.approx(0.125)
    assert next_score(0.8, "partly") == 0.8  # a partly never lowers a strong idea
    assert next_score(0.0, "missing") == 0.1  # a first miss gives a small floor, not zero
    assert next_score(0.1, "missing") == 0.1
    assert next_score(1.0, "missing") == pytest.approx(0.85)
    with pytest.raises(ValueError):
        next_score(0.5, "great")


def test_session_length_is_recorded_and_capped(store):
    sid = store.start_session(1, "t1", now=T0)
    assert store.end_session(sid, now=T0 + 600) == 600
    sid = store.start_session(1, "t1", now=T0 + 1000)
    assert store.end_session(sid, now=T0 + 1000 + 10 * 3600) == 3 * 3600  # phone left on a table
    with pytest.raises(KeyError):
        store.end_session(9999)
    with pytest.raises(ValueError):
        store.start_session(1, "t1", kind="chat")


def test_record_idea_updates_mastery_and_rejects_bad_input(store):
    sid = store.start_session(1, "t1", now=T0)
    assert store.record_idea(sid, "i1", "partly", "some words", now=T0) == pytest.approx(0.125)
    assert store.record_idea(sid, "i1", "covered", "all words", probe_attempts=1, now=T0 + 5) == pytest.approx(0.5625)
    m = store.mastery_for(1, "t1")
    assert len(m) == 1 and m[0]["attempts"] == 2 and m[0]["last_status"] == "covered"
    with pytest.raises(ValueError):
        store.record_idea(sid, "i1", "perfect")
    with pytest.raises(KeyError):
        store.record_idea(9999, "i1", "covered")
    assert store.mastery_for(2) == []  # another student's progress is separate


def test_weakest_first_and_topic_filter(store):
    s1 = store.start_session(1, "t1", now=T0)
    s2 = store.start_session(1, "t2", now=T0)
    store.record_idea(s1, "a", "covered", now=T0)
    store.record_idea(s1, "b", "missing", now=T0)
    store.record_idea(s2, "c", "partly", now=T0)
    assert [w["idea_id"] for w in store.weakest(1, 3)] == ["b", "c", "a"]
    assert [w["idea_id"] for w in store.weakest(1, 3, topic_ids=["t2"])] == ["c"]
    assert len(store.weakest(1, 1)) == 1


def test_revisits_are_3_7_21_days_replaced_and_due_in_order(store):
    ids = store.schedule_revisits(1, "t1", now=T0)
    assert len(ids) == 3
    assert store.due_revisits(1, now=T0 + 2 * DAY) == []
    due = store.due_revisits(1, now=T0 + 8 * DAY)
    assert [d["interval_days"] for d in due] == [3, 7]
    store.complete_revisit(due[0]["id"], now=T0 + 8 * DAY)
    assert [d["interval_days"] for d in store.due_revisits(1, now=T0 + 8 * DAY)] == [7]
    store.schedule_revisits(1, "t1", now=T0 + 10 * DAY)  # re-teaching restarts the pending ones only
    pending = store.conn.execute("SELECT COUNT(*) FROM revisits WHERE done_at IS NULL").fetchone()[0]
    assert pending == 3
    assert store.conn.execute("SELECT COUNT(*) FROM revisits WHERE done_at IS NOT NULL").fetchone()[0] == 1


def test_gaps_open_then_fixed(store):
    g = store.record_gap(1, "t9", "i1", "t3", now=T0)
    assert [x["prerequisite_topic"] for x in store.open_gaps(1)] == ["t3"]
    store.fix_gap(g, now=T0 + 60)
    assert store.open_gaps(1) == []


def test_streak_counts_consecutive_indian_days(store):
    # T0 is 13:30 IST. Sessions on three consecutive IST days, then a gap.
    for k in (0, 1, 2):
        store.start_session(1, "t1", now=T0 - k * DAY)
    store.start_session(1, "t1", now=T0 - 5 * DAY)
    assert store.streak(1, now=T0) == 3
    assert store.streak(1, now=T0 + DAY) == 3  # not lost before today's practice
    assert store.streak(1, now=T0 + 2 * DAY) == 0
    assert store.streak(2, now=T0) == 0


def test_summary_counts_the_window(store):
    s = store.start_session(1, "t1", now=T0)
    store.record_idea(s, "a", "covered", now=T0 + 10)
    store.record_idea(s, "b", "missing", now=T0 + 20)
    store.end_session(s, now=T0 + 900)
    g = store.record_gap(1, "t1", "b", "t0", now=T0 + 30)
    store.fix_gap(g, now=T0 + 40)
    old = store.start_session(1, "t0", now=T0 - 30 * DAY)
    store.record_idea(old, "z", "covered", now=T0 - 30 * DAY)
    out = store.summary(1, since=T0 - DAY, now=T0 + 1000)
    assert out["sessions"] == 1 and out["minutes"] == 15.0 and out["topics"] == ["t1"]
    assert out["ideas"] == {"covered": 1, "partly": 0, "missing": 1}
    assert out["gaps_found"] == 1 and out["gaps_fixed"] == 1 and out["streak_days"] == 1


def test_deleting_a_profile_deletes_their_progress(store, conn):
    s = store.start_session(1, "t1", now=T0)
    store.record_idea(s, "a", "covered", now=T0)
    store.schedule_revisits(1, "t1", now=T0)
    store.record_gap(1, "t1", "a", "t0", now=T0)
    conn.execute("DELETE FROM profiles WHERE id = 1")
    conn.commit()
    for table in ("lesson_sessions", "idea_results", "mastery", "revisits", "gaps"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table


def test_ladder_level_memory_best_level():
    import sqlite3 as _sq
    from app import db as _db
    import tempfile, os
    from app.progress.store import ProgressStore as _PS
    d = tempfile.mkdtemp()
    path = os.path.join(d, "t.db")
    _db.migrate(path)
    conn = _db.connect(path)
    conn.execute("INSERT INTO family (id, parent_pin_hash, created_at) VALUES (1, 'x', 'now')")
    conn.execute("INSERT INTO profiles (id, family_id, display_name, username, credential_type, password_hash,"
                 " class, school, board, medium, talk_language, avatar, parent_consent, consent_at, created_at,"
                 " updated_at) VALUES (1, 1, 'A', 'a', 'pin', 'h', 8, 's', 'TN_STATE_BOARD', 'tamil', 'tamil',"
                 " 'leaf', 1, 'now', 'now', 'now')")
    s = _PS(conn)
    assert s.best_level(1) == 1
    s.record_ladder_level(1, "idea-x", 2, True, now=1)
    s.record_ladder_level(1, "idea-y", 3, True, now=2)
    s.record_ladder_level(1, "idea-z", 4, False, now=3)  # not understood: ignored
    assert s.best_level(1) == 2  # tie 2 vs 3 goes to the lower level
    s.record_ladder_level(1, "idea-w", 3, True, now=4)
    assert s.best_level(1) == 3
    try:
        s.record_ladder_level(1, "i", 5, True)
        raise AssertionError("level 5 accepted")
    except ValueError:
        pass
    conn.close()
