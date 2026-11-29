from .conftest import ORIGIN, class6


def test_login_and_logout(client, family):
    kid6, kid9 = family
    assert client.get("/api/me").status_code == 401
    res = client.post("/api/login", json={"profile_id": kid6["id"], "secret": "4826"},
                      headers=ORIGIN)
    assert res.status_code == 200
    assert res.json()["id"] == kid6["id"]
    assert client.get("/api/me").json()["display_name"] == "கவின்"

    res = client.post("/api/login", json={"username": "MEENA", "secret": "sunflower-77"},
                      headers=ORIGIN)
    assert res.status_code == 200
    assert client.get("/api/me").json()["id"] == kid9["id"]

    assert client.post("/api/logout", headers=ORIGIN).json() == {"ok": True}
    assert client.get("/api/me").status_code == 401


def test_wrong_secret_then_lockout_with_growing_wait(client, family, clock):
    kid6, _ = family
    bad = {"profile_id": kid6["id"], "secret": "0000"}
    for left in (4, 3, 2, 1):
        res = client.post("/api/login", json=bad, headers=ORIGIN)
        assert res.status_code == 401
        assert res.json()["error"] == "wrong_secret"
        assert res.json()["attempts_left"] == left
        assert "0000" not in res.text
    res = client.post("/api/login", json=bad, headers=ORIGIN)
    assert res.status_code == 429
    assert res.headers["Retry-After"] == "30"
    assert res.json()["retry_after"] == 30
    # Even the right PIN waits while locked, and the username form shares the counter.
    good = {"profile_id": kid6["id"], "secret": "4826"}
    assert client.post("/api/login", json=good, headers=ORIGIN).status_code == 429
    assert client.post("/api/login", json={"username": "kavin", "secret": "4826"},
                       headers=ORIGIN).status_code == 429
    clock.advance(31)
    res = client.post("/api/login", json=bad, headers=ORIGIN)
    assert res.status_code == 429 and res.json()["retry_after"] == 60  # doubled
    clock.advance(61)
    assert client.post("/api/login", json=good, headers=ORIGIN).status_code == 200
    # Success cleared the counter.
    assert client.post("/api/login", json=bad, headers=ORIGIN).json()["attempts_left"] == 4


def test_ip_limit_covers_many_usernames(client, family, clock):
    for i in range(19):
        res = client.post("/api/login", json={"username": f"nobody{i}", "secret": "whatever"},
                          headers=ORIGIN)
        assert res.status_code == 401
    res = client.post("/api/login", json={"username": "nobody99", "secret": "whatever"},
                      headers=ORIGIN)
    assert res.status_code == 429
    assert int(res.headers["Retry-After"]) > 0


def test_cookie_flags(client):
    res = client.post("/api/profiles", json=class6(), headers=ORIGIN)
    cookie = res.headers["set-cookie"]
    assert "kt_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Max-Age=2592000" in cookie
    assert "Path=/" in cookie
    assert "Secure" not in cookie
    client.cookies.clear()
    res = client.post("/api/login", json={"username": "kavin", "secret": "4826"},
                      headers={**ORIGIN, "X-Forwarded-Proto": "https"})
    assert "Secure" in res.headers["set-cookie"]


def test_sliding_refresh(client, family, clock):
    kid6, _ = family
    client.post("/api/login", json={"profile_id": kid6["id"], "secret": "4826"}, headers=ORIGIN)
    clock.advance(10 * 24 * 3600)
    res = client.get("/api/me")
    assert res.status_code == 200
    assert "Max-Age=2592000" in res.headers.get("set-cookie", "")
    clock.advance(25 * 24 * 3600)  # 35 days after login, 25 after the refresh
    assert client.get("/api/me").status_code == 200
    clock.advance(31 * 24 * 3600)
    assert client.get("/api/me").status_code == 401


def test_cross_origin_post_is_rejected(client, family):
    kid6, _ = family
    body = {"profile_id": kid6["id"], "secret": "4826"}
    res = client.post("/api/login", json=body, headers={"Origin": "https://evil.example"})
    assert res.status_code == 403
    assert res.json()["error"] == "bad_origin"
    res = client.post("/api/login", json=body, headers={"Sec-Fetch-Site": "cross-site"})
    assert res.status_code == 403
    assert client.post("/api/login", json=body, headers=ORIGIN).status_code == 200
    # The Vite dev server origin is allowed by default.
    assert client.post("/api/login", json=body,
                       headers={"Origin": "http://localhost:5173"}).status_code == 200
    res = client.patch("/api/me", json={"school": "x"}, headers={"Origin": "http://evil.test"})
    assert res.status_code == 403
