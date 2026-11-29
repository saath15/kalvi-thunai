"""The kt_family cookie and demo families: two browsers never see each other's family."""

import time

import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.auth import families

from .conftest import ORIGIN, class6, class9


def test_sign_up_gives_the_browser_a_family_cookie(client):
    res = client.post("/api/profiles", json=class6(), headers=ORIGIN)
    cookie = [c for c in res.headers.get_list("set-cookie") if c.startswith("kt_family=")][0]
    assert "HttpOnly" in cookie and "Max-Age=604800" in cookie and "samesite=lax" in cookie.lower()


def test_another_browser_does_not_see_the_family_until_it_signs_in(app):
    home = TestClient(app)
    kid = home.post("/api/profiles", json=class6(), headers=ORIGIN).json()
    other = TestClient(app)
    listing = other.get("/api/profiles").json()
    assert listing == {"profiles": [], "family_has_parent_pin": True}
    assert other.get("/api/family").json() == {"has_parent_pin": True, "profile_count": 0}
    assert other.post("/api/login", json={"username": "kavin", "secret": "4826"},
                      headers=ORIGIN).status_code == 200
    other.post("/api/logout", headers=ORIGIN)
    assert [p["id"] for p in other.get("/api/profiles").json()["profiles"]] == [kid["id"]]


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setenv("KT_DEMO_FAMILIES", "1")


def test_demo_two_browsers_are_two_families(app, demo):
    a, b = TestClient(app), TestClient(app)
    assert a.get("/api/profiles").json() == {"profiles": [], "family_has_parent_pin": False}
    assert b.get("/api/profiles").json() == {"profiles": [], "family_has_parent_pin": False}
    kid_a = a.post("/api/profiles", json=class6(), headers=ORIGIN).json()
    kid_b = b.post("/api/profiles", json=class9(parent_pin="1357"), headers=ORIGIN).json()
    a.post("/api/logout", headers=ORIGIN)
    b.post("/api/logout", headers=ORIGIN)
    assert [p["id"] for p in a.get("/api/profiles").json()["profiles"]] == [kid_a["id"]]
    assert [p["id"] for p in b.get("/api/profiles").json()["profiles"]] == [kid_b["id"]]
    assert a.get("/api/profiles").json()["family_has_parent_pin"] is True
    # B's parent PIN means nothing to A's family, and B's parent cannot delete A's child
    assert a.post("/api/family/verify-pin", json={"pin": "1357"}, headers=ORIGIN).status_code == 403
    assert b.post("/api/family/verify-pin", json={"pin": "1357"}, headers=ORIGIN).status_code == 200
    res = b.request("DELETE", f"/api/profiles/{kid_a['id']}", json={"confirm": True}, headers=ORIGIN)
    assert res.status_code == 404
    res = b.request("DELETE", f"/api/profiles/{kid_a['id']}", json={"confirm": True, "parent_pin": "9051"},
                    headers=ORIGIN)
    assert res.status_code == 403  # A's PIN checked against B's family
    # the parent's report view shows only B's children
    kids = [c["profile"]["id"] for c in b.get("/api/family/reports").json()["children"]]
    assert kids == [kid_b["id"]]
    with dbmod.connect(app.state.settings.db_file) as conn:
        assert conn.execute("SELECT COUNT(*) FROM family WHERE demo = 1").fetchone()[0] == 2


def test_demo_second_sign_up_needs_that_familys_pin(app, demo):
    a = TestClient(app)
    a.post("/api/profiles", json=class6(), headers=ORIGIN)
    res = a.post("/api/profiles", json=class9(parent_pin="1111"), headers=ORIGIN)
    assert res.status_code == 403 and res.json()["error"] == "wrong_parent_pin"
    assert a.post("/api/profiles", json=class9(), headers=ORIGIN).status_code == 201


def test_demo_new_families_are_capped_per_address(app, demo, monkeypatch):
    monkeypatch.setattr(families, "MAX_NEW_PER_ADDRESS", 2)
    assert TestClient(app).get("/api/profiles").status_code == 200
    assert TestClient(app).get("/api/profiles").status_code == 200
    res = TestClient(app).get("/api/profiles")
    assert res.status_code == 429 and res.json()["error"] == "too_many_families"


def test_only_empty_abandoned_families_are_cleaned_a_students_work_is_kept(app, demo):
    a = TestClient(app)
    kid = a.post("/api/profiles", json=class6(), headers=ORIGIN).json()
    assert TestClient(app).get("/api/profiles").status_code == 200  # a visitor who never signed up
    conn = dbmod.connect(app.state.settings.db_file)
    try:
        conn.execute("UPDATE family SET last_seen = ?", (time.time() - 8 * 86400,))
        conn.commit()
        assert families.cleanup(conn) == 1  # the empty one only
        assert conn.execute("SELECT COUNT(*) FROM profiles WHERE id = ?", (kid["id"],)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM family").fetchone()[0] == 1
    finally:
        conn.close()


def test_single_family_mode_ignores_demo_rows(app):
    """Without the flag the server keeps one family, as before."""
    a = TestClient(app)
    a.post("/api/profiles", json=class6(), headers=ORIGIN)
    b = TestClient(app)
    res = b.post("/api/profiles", json=class9(parent_pin="1111"), headers=ORIGIN)
    assert res.status_code == 403  # the one family's PIN is needed
    with dbmod.connect(app.state.settings.db_file) as conn:
        assert conn.execute("SELECT COUNT(*) FROM family").fetchone()[0] == 1


def test_fresh_browser_signs_in_by_username_and_sees_the_siblings(app):
    home = TestClient(app)
    kid6 = home.post("/api/profiles", json=class6(), headers=ORIGIN).json()
    kid9 = home.post("/api/profiles", json=class9(), headers=ORIGIN).json()
    fresh = TestClient(app)  # new device, cleared cookies or an expired kt_family
    assert fresh.get("/api/profiles").json()["profiles"] == []
    wrong = fresh.post("/api/login", json={"username": "meena", "secret": "nope-nope-1"}, headers=ORIGIN)
    unknown = fresh.post("/api/login", json={"username": "nobody", "secret": "nope-nope-1"}, headers=ORIGIN)
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"] == unknown.json()["error"] == "wrong_secret"
    res = fresh.post("/api/login", json={"username": "Meena", "secret": "sunflower-77"}, headers=ORIGIN)
    assert res.status_code == 200 and "kt_family=" in res.headers.get("set-cookie", "")
    assert [p["id"] for p in fresh.get("/api/profiles").json()["profiles"]] == [kid6["id"], kid9["id"]]


def test_parent_sign_in_with_pin_and_a_childs_username(app):
    home = TestClient(app)
    kid6 = home.post("/api/profiles", json=class6(), headers=ORIGIN).json()
    fresh = TestClient(app)
    wrong = fresh.post("/api/family/parent-login", json={"username": "kavin", "pin": "1111"}, headers=ORIGIN)
    unknown = fresh.post("/api/family/parent-login", json={"username": "nobody", "pin": "1111"}, headers=ORIGIN)
    assert wrong.status_code == unknown.status_code == 403
    assert {k: v for k, v in wrong.json().items()} == {k: v for k, v in unknown.json().items()}
    res = fresh.post("/api/family/parent-login", json={"username": "kavin", "pin": "9051"}, headers=ORIGIN)
    assert res.status_code == 200 and res.json()["profile_count"] == 1
    assert [p["id"] for p in fresh.get("/api/profiles").json()["profiles"]] == [kid6["id"]]
    assert fresh.get("/api/family/settings").status_code == 200  # parent token works


def test_parent_sign_in_locks_after_five_wrong_tries(app):
    home = TestClient(app)
    home.post("/api/profiles", json=class6(), headers=ORIGIN)
    fresh = TestClient(app)
    codes = [fresh.post("/api/family/parent-login", json={"username": "kavin", "pin": "1111"},
                        headers=ORIGIN).status_code for _ in range(6)]
    assert codes[-1] == 429
    res = fresh.post("/api/family/parent-login", json={"username": "kavin", "pin": "9051"}, headers=ORIGIN)
    assert res.status_code == 429  # even the right PIN waits out the lock
    codes = [fresh.post("/api/family/parent-login", json={"username": "ghost", "pin": "1111"},
                        headers=ORIGIN).status_code for _ in range(6)]
    assert codes[-1] == 429  # unknown names lock the same way
