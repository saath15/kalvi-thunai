import sqlite3

from app.auth import audit

from .conftest import ORIGIN
from .test_admin import _admin_login, _create_admin

WRONG_PIN = "7319"
WRONG_ADMIN_PW = "Zq8-wrong-admin-pw"
CLIENT_IP = "testclient"  # what TestClient reports as the peer


def _dump(app) -> str:
    with sqlite3.connect(app.state.settings.db_file) as conn:
        return "\n".join(conn.iterdump())


def _audit_rows(app):
    with sqlite3.connect(app.state.settings.db_file) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute("SELECT * FROM audit_log ORDER BY id")]


def _read_audit(client, **params):
    return client.get("/api/family/audit", params=params, headers={"X-Parent-Pin": "9051"})


def test_failures_and_lockout_are_logged_without_secrets(app, client, family):
    kid6, _ = family
    client.post("/api/login", json={"profile_id": kid6["id"], "secret": "4826"}, headers=ORIGIN)
    for _ in range(5):
        client.post("/api/family/verify-pin", json={"pin": WRONG_PIN}, headers=ORIGIN)
    res = client.post("/api/family/verify-pin", json={"pin": WRONG_PIN}, headers=ORIGIN)
    assert res.status_code == 429

    rows = _audit_rows(app)
    kinds = [(r["kind"], r["count"]) for r in rows]
    # Sign-up of the second child checked the PIN once (ok), then 5 failures collapse into one
    # row, the 5th triggered the lock, and the try while locked collapses into that lock row.
    assert ("parent_pin_failed", 5) in kinds
    assert ("parent_pin_locked", 2) in kinds
    assert all(r["subject"] is None for r in rows if r["kind"].startswith("parent"))
    assert rows[-1]["profile_id"] == kid6["id"]  # the student session that was attached

    dump = _dump(app)
    assert WRONG_PIN not in dump
    assert "9051" not in dump and "4826" not in dump
    assert CLIENT_IP not in dump


def test_admin_failures_logged_with_username_only(app, client):
    _create_admin(app)
    for _ in range(5):
        _admin_login(client, WRONG_ADMIN_PW)
    assert _admin_login(client, WRONG_ADMIN_PW).status_code == 429
    _admin_login(client, WRONG_ADMIN_PW, username="ghost")
    rows = _audit_rows(app)
    assert [(r["kind"], r["subject"], r["count"]) for r in rows] == [
        ("admin_login_failed", "owner", 5),
        ("admin_login_locked", "owner", 2),
        ("admin_login_failed", "ghost", 1),
    ]
    dump = _dump(app)
    assert WRONG_ADMIN_PW not in dump and "wrong-admin" not in dump and "Zq8" not in dump


def test_ip_is_only_a_salted_8_hex_hash(app, client, family):
    client.post("/api/family/verify-pin", json={"pin": WRONG_PIN}, headers=ORIGIN)
    client.post("/api/family/verify-pin", json={"pin": WRONG_PIN},
                headers={**ORIGIN, "X-Forwarded-For": "203.0.113.9"})
    rows = _audit_rows(app)
    for r in rows:
        assert len(r["ip_hash"]) == 8 and int(r["ip_hash"], 16) >= 0
    import hashlib
    plain = hashlib.sha256(CLIENT_IP.encode()).hexdigest()[:8]
    assert all(r["ip_hash"] != plain for r in rows)  # salted, not a bare hash
    assert "203.0.113.9" not in _dump(app)


def test_parent_can_read_student_cannot(app, client, family):
    kid6, _ = family
    client.post("/api/family/verify-pin", json={"pin": WRONG_PIN}, headers=ORIGIN)
    client.post("/api/login", json={"profile_id": kid6["id"], "secret": "4826"}, headers=ORIGIN)
    res = client.get("/api/family/audit")
    assert res.status_code == 403 and res.json()["error"] == "parent_pin_required"
    assert client.get("/api/family/audit",
                      headers={"X-Parent-Pin": "0000"}).status_code == 403

    res = _read_audit(client)
    assert res.status_code == 200
    events = res.json()["events"]
    assert events[0]["kind"] == "parent_pin_ok"  # newest first: this very read
    failed = [e for e in events if e["kind"] == "parent_pin_failed"]
    assert len(failed) == 2 and all(set(e) >= {"ts", "kind", "subject", "ip_hash", "count"}
                                    for e in events)
    assert WRONG_PIN not in res.text and "0000" not in res.text and "9051" not in res.text

    # The parent cookie works too.
    client.post("/api/family/verify-pin", json={"pin": "9051"}, headers=ORIGIN)
    assert client.get("/api/family/audit", params={"limit": 1}).json()["events"].__len__() == 1
    assert client.get("/api/family/audit", params={"limit": 500}).status_code == 422


def test_runs_split_after_a_minute(app, client, family, clock):
    client.post("/api/family/verify-pin", json={"pin": WRONG_PIN}, headers=ORIGIN)
    clock.advance(30)
    client.post("/api/family/verify-pin", json={"pin": WRONG_PIN}, headers=ORIGIN)
    clock.advance(61)
    client.post("/api/family/verify-pin", json={"pin": WRONG_PIN}, headers=ORIGIN)
    failed = [r["count"] for r in _audit_rows(app) if r["kind"] == "parent_pin_failed"]
    assert failed == [2, 1]


def test_cap_keeps_newest_rows(app, client, family, monkeypatch):
    monkeypatch.setattr(audit, "MAX_ROWS", 10)
    from app import db as dbmod
    conn = dbmod.connect(app.state.settings.db_file)
    try:
        for i in range(25):
            # alternate kinds so nothing collapses
            audit.record(conn, "parent_pin_failed" if i % 2 else "parent_pin_ok", ip=f"10.0.0.{i}")
    finally:
        conn.close()
    rows = _audit_rows(app)
    assert len(rows) == 10
    assert rows[-1]["kind"] == "parent_pin_ok"  # i = 24 is the newest
