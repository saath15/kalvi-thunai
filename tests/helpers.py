"""Sign a throwaway student up in a temp database (tests only; nothing is shipped)."""

ORIGIN = {"Origin": "http://testserver"}


def sign_up(client, klass: int = 8, medium: str = "english", username: str = "testchild",
            parent_pin: str = "9051"):
    """Create a student through the real sign-up route; the client keeps the session cookie."""
    res = client.post("/api/profiles", headers=ORIGIN, json={
        "display_name": "Test Child", "class": klass, "school": "Test School",
        "board": "TN_STATE_BOARD", "medium": medium, "talk_language": "tanglish", "avatar": "leaf",
        "username": username, "credential_type": "password", "secret": "test-secret-123",
        "parent_pin": parent_pin, "parent_consent": True,
    })
    assert res.status_code == 201, res.text
    return client
