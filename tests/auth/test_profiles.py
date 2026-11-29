import sqlite3

from app.auth.hashing import hash_secret, token_hash, verify_secret

from .conftest import ORIGIN, class6, class9


def _db(app):
    conn = sqlite3.connect(app.state.settings.db_file)
    conn.row_factory = sqlite3.Row
    return conn


def test_hash_is_not_the_secret_and_verifies():
    h = hash_secret("sunflower-77")
    assert "sunflower" not in h
    assert h.startswith("scrypt$16384$8$1$")
    assert verify_secret("sunflower-77", h)
    assert not verify_secret("sunflower-78", h)
    assert hash_secret("sunflower-77") != h  # random salt
    assert not verify_secret("x", "garbage")


def test_two_profiles_on_one_family(client, family, app):
    kid6, kid9 = family
    assert kid6["class"] == 6 and kid6["credential_type"] == "pin" and kid6["pin_allowed"]
    assert kid9["class"] == 9 and kid9["credential_type"] == "password"
    assert kid9["username"] == "meena"  # stored lower case
    assert kid6["parent_consent"] is True and kid6["consent_at"]
    for p in family:
        assert "secret" not in p and "password_hash" not in p

    listing = client.get("/api/profiles").json()
    assert listing["family_has_parent_pin"] is True
    assert [p["id"] for p in listing["profiles"]] == [kid6["id"], kid9["id"]]
    assert set(listing["profiles"][0]) == {"id", "display_name", "avatar", "class",
                                           "credential_type"}

    with _db(app) as conn:
        assert conn.execute("SELECT COUNT(*) FROM family").fetchone()[0] == 1
        rows = conn.execute("SELECT password_hash, family_id FROM profiles").fetchall()
        assert len({r["family_id"] for r in rows}) == 1
        for r in rows:
            assert r["password_hash"].startswith("scrypt$")
            assert "4826" not in r["password_hash"] and "sunflower" not in r["password_hash"]
        fam = conn.execute("SELECT parent_pin_hash FROM family").fetchone()[0]
        assert verify_secret("9051", fam)


def test_signup_logs_in_and_session_stores_only_a_hash(client, app):
    res = client.post("/api/profiles", json=class6(), headers=ORIGIN)
    token = res.cookies.get("kt_session")
    assert token and len(token) >= 40
    assert client.get("/api/me").json()["username"] == "kavin"
    with _db(app) as conn:
        stored = [r[0] for r in conn.execute("SELECT token_hash FROM sessions")]
    assert stored == [token_hash(token)]
    assert token not in stored


def test_second_child_needs_the_right_parent_pin(client, family):
    res = client.post("/api/profiles", json=class9(username="ravi9", parent_pin="0000"),
                      headers=ORIGIN)
    assert res.status_code == 403
    assert res.json()["error"] == "wrong_parent_pin"
    res = client.post("/api/profiles", json=class9(username="ravi9", parent_pin=None),
                      headers=ORIGIN)
    assert res.status_code == 403
    assert res.json()["error"] == "parent_pin_required"


def test_duplicate_username_is_case_insensitive(client, family):
    res = client.post("/api/profiles", json=class9(username="MEENA"), headers=ORIGIN)
    assert res.status_code == 409
    body = res.json()
    assert body["error"] == "username_taken"
    assert body["suggestions"] and "meena" not in body["suggestions"]


def test_cbse_sign_up_is_declined(client):
    res = client.post("/api/profiles", json=class6(board="CBSE"), headers=ORIGIN)
    assert res.status_code == 422
    assert res.json()["error"] == "board_coming_soon"


def test_consent_is_required(client):
    res = client.post("/api/profiles", json=class6(parent_consent=False), headers=ORIGIN)
    assert res.status_code == 422
    assert res.json()["error"] == "consent_required"


def test_pin_only_for_class_6_and_7(client):
    res = client.post("/api/profiles", json=class9(credential_type="pin", secret="1234"),
                      headers=ORIGIN)
    assert res.status_code == 422
    assert "Class 6 and 7" in res.json()["message"]


def test_validation_errors_never_echo_secrets(client):
    cases = [
        class9(secret="abc12"),                   # too short password
        class6(secret="48a6"),                    # PIN not digits
        class6(secret="4826", parent_pin="12x"),  # bad parent PIN
        class6(secret=48264826, **{"class": 42}),  # wrong type + bad class
        class6(secret={"nested": "S3cretValue!"}),
    ]
    for body in cases:
        res = client.post("/api/profiles", json=body, headers=ORIGIN)
        assert res.status_code == 422, res.text
        text = res.text
        for secret in ("abc12", "48a6", "12x", "48264826", "S3cretValue", "4826", "9051"):
            assert secret not in text, (secret, text)
        assert "input" not in res.json().get("fields", [{}])[0]


def test_username_suggestions(client, family):
    tamil = client.get("/api/username-suggest", params={"name": "கவின்"}).json()["suggestions"]
    assert tamil and all(s.isascii() for s in tamil)
    assert "kavin" not in tamil  # taken by the Class 6 child
    assert any(s.startswith("kavin") for s in tamil)
    latin = client.get("/api/username-suggest", params={"name": "Arun Prakash"}).json()
    assert latin["suggestions"][0] == "arun"
    assert len(set(latin["suggestions"])) == len(latin["suggestions"])


def test_family_status(client):
    assert client.get("/api/family").json() == {"has_parent_pin": False, "profile_count": 0}


def test_the_book_medium_decides_the_talk_language_until_one_is_chosen(client):
    short = {"display_name": "Selvi", "class": 8, "medium": "tamil", "username": "selvi8",
             "credential_type": "password", "secret": "selvi-pass-8", "parent_consent": True}
    me = client.post("/api/profiles", json=short, headers=ORIGIN).json()
    assert (me["medium"], me["talk_language"]) == ("tamil", "tamil")
    me = client.patch("/api/me", json={"medium": "english"}, headers=ORIGIN).json()
    assert me["talk_language"] == "english"  # nothing else was chosen: it follows the medium
    me = client.patch("/api/me", json={"talk_language": "tanglish"}, headers=ORIGIN).json()
    me = client.patch("/api/me", json={"medium": "tamil"}, headers=ORIGIN).json()
    assert me["talk_language"] == "tanglish"  # a chosen language stays
    other = client.post("/api/profiles", json={**short, "username": "ravi8", "display_name": "Ravi",
                                               "medium": "english"}, headers=ORIGIN)
    assert other.status_code in (201, 403)
    if other.status_code == 201:
        assert other.json()["talk_language"] == "english"
