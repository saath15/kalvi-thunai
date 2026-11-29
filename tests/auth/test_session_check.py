from .conftest import ORIGIN, class6


def test_session_signed_out_is_200_false(client):
    r = client.get("/api/session")
    assert r.status_code == 200 and r.json() == {"authenticated": False}
    assert client.get("/api/me").status_code == 401  # real API use still gets 401


def test_session_signed_in_has_me_fields(client):
    created = client.post("/api/profiles", json=class6(), headers=ORIGIN)
    assert created.status_code == 201
    r = client.get("/api/session")
    assert r.status_code == 200
    body = r.json()
    assert body["authenticated"] is True
    assert body["profile"] == client.get("/api/me").json()
    assert "password_hash" not in body["profile"] and "secret" not in str(body)


def test_session_after_logout_is_false(client):
    client.post("/api/profiles", json=class6(), headers=ORIGIN)
    client.post("/api/logout", headers=ORIGIN)
    assert client.get("/api/session").json() == {"authenticated": False}
