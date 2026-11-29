import io
import sqlite3
import sys
import types

import pytest

from app.auth.__main__ import main as cli

from .conftest import ORIGIN

ADMIN_PW = "owner-pass-2026"


class FakeStdin(io.StringIO):
    def isatty(self) -> bool:
        return False


def _create_admin(app, username="owner", password=ADMIN_PW):
    out = io.StringIO()
    code = cli(["--db", str(app.state.settings.db_file), "create-admin", "--username", username],
               stdin=FakeStdin(password + "\n"), out=out)
    return code, out.getvalue()


def _admin_login(client, password=ADMIN_PW, username="owner"):
    return client.post("/api/admin/login", json={"username": username, "password": password},
                       headers=ORIGIN)


def test_cli_creates_admin_without_echoing_password(app):
    code, out = _create_admin(app)
    assert code == 0 and "owner" in out
    assert ADMIN_PW not in out
    with sqlite3.connect(app.state.settings.db_file) as conn:
        stored = conn.execute("SELECT password_hash FROM admins").fetchone()[0]
    assert stored.startswith("scrypt$") and ADMIN_PW not in stored
    code, out = _create_admin(app)
    assert code == 1 and "already exists" in out


def test_cli_rejects_short_password_and_has_no_password_flag(app, capsys):
    code, out = _create_admin(app, password="short")
    assert code == 2
    assert "at least 10" in out
    with pytest.raises(SystemExit):
        cli(["--db", str(app.state.settings.db_file), "create-admin", "--username", "x1x",
             "--password", "argv-secret"], stdin=FakeStdin(""), out=io.StringIO())
    assert "argv-secret" not in capsys.readouterr().out


def test_cli_set_password_signs_out(app, client):
    _create_admin(app)
    assert _admin_login(client).status_code == 200
    out = io.StringIO()
    code = cli(["--db", str(app.state.settings.db_file), "set-admin-password", "--username",
                "OWNER"], stdin=FakeStdin("another-pass-99\n"), out=out)
    assert code == 0
    assert client.get("/api/admin/me").status_code == 401
    assert _admin_login(client, "another-pass-99").status_code == 200


def test_admin_login_me_logout_and_cookie(app, client):
    _create_admin(app)
    assert client.get("/api/admin/me").status_code == 401
    res = _admin_login(client)
    assert res.status_code == 200 and res.json()["role"] == "admin"
    cookie = res.headers["set-cookie"]
    assert "kt_admin=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "Path=/api/admin" in cookie and "kt_session" not in cookie
    assert client.get("/api/admin/me").json()["username"] == "owner"
    assert client.post("/api/admin/logout", headers=ORIGIN).json() == {"ok": True}
    assert client.get("/api/admin/me").status_code == 401


def test_no_endpoint_creates_an_admin(client):
    paths = [r.path for r in client.app.routes]
    assert not any("admin" in p and ("create" in p or "signup" in p or "register" in p)
                   for p in paths)
    res = client.post("/api/admin", json={"username": "x", "password": "y" * 12}, headers=ORIGIN)
    assert res.status_code in (404, 405)


def test_student_session_is_not_accepted_on_admin_routes(app, client, family):
    kid6, _ = family
    client.post("/api/login", json={"profile_id": kid6["id"], "secret": "4826"}, headers=ORIGIN)
    student_token = client.cookies.get("kt_session")
    for path in ("/api/admin/me", "/api/admin/books"):
        assert client.get(path).status_code == 401
        # Even if the student token is put in the admin cookie slot.
        assert client.get(path, cookies={"kt_admin": student_token}).status_code == 401
    assert client.post("/api/admin/reindex", json={}, headers=ORIGIN).status_code == 401


def test_admin_session_is_not_accepted_on_student_routes(app, client):
    _create_admin(app)
    _admin_login(client)
    admin_token = client.cookies.get("kt_admin")
    assert admin_token
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", cookies={"kt_session": admin_token}).status_code == 401
    assert client.patch("/api/me", json={"class": 7}, headers=ORIGIN,
                        cookies={"kt_session": admin_token}).status_code == 401


def test_admin_lockout(app, client, clock):
    _create_admin(app)
    for left in (4, 3, 2, 1):
        res = _admin_login(client, "wrong-password")
        assert res.status_code == 401 and res.json()["attempts_left"] == left
    res = _admin_login(client, "wrong-password")
    assert res.status_code == 429 and res.headers["Retry-After"] == "30"
    assert _admin_login(client).status_code == 429
    clock.advance(31)
    assert _admin_login(client).status_code == 200


def test_books_and_reindex_are_honest_without_helpers(app, client, monkeypatch):
    monkeypatch.setitem(sys.modules, "app.book.admin", None)  # import fails
    _create_admin(app)
    _admin_login(client)
    body = client.get("/api/admin/books").json()
    assert body["books"] == [] and body["count"] == 0 and "not available" in body["note"]
    res = client.post("/api/admin/reindex", json={}, headers=ORIGIN)
    assert res.status_code == 501 and res.json()["error"] == "not_available"


def test_books_and_reindex_use_the_book_helpers(app, client, monkeypatch):
    mod = types.ModuleType("app.book.admin")
    seen = {}
    mod.list_books = lambda data_dir: [{"id": "sci-9-tm", "status": "ingested", "pages": 212,
                                        "sections": 48, "eval_score": 0.81}]

    def reindex(data_dir, book_id=None):
        seen["book_id"] = book_id
        return {"started": True}

    mod.reindex = reindex
    monkeypatch.setitem(sys.modules, "app.book.admin", mod)
    _create_admin(app)
    _admin_login(client)
    body = client.get("/api/admin/books").json()
    assert body["count"] == 1 and body["books"][0]["pages"] == 212 and "note" not in body
    res = client.post("/api/admin/reindex", json={"book_id": "sci-9-tm"}, headers=ORIGIN)
    assert res.json() == {"ok": True, "started": True} and seen["book_id"] == "sci-9-tm"


def test_cli_ignores_the_byte_order_mark_and_crlf_that_powershell_adds(app, client):
    """`'secret' | python -m app.auth create-admin --password-stdin` in Windows PowerShell 5.1 sends a
    UTF-8 BOM plus CRLF; the stored password must still be the plain text."""
    out = io.StringIO()
    code = cli(["--db", str(app.state.settings.db_file), "create-admin", "--username", "owner"],
               stdin=FakeStdin("\ufeff" + ADMIN_PW + "\r\n"), out=out)
    assert code == 0
    assert _admin_login(client).status_code == 200  # the plain password logs in
