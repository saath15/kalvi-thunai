import pytest
from fastapi.testclient import TestClient

from app.auth import security
from app.config import load_settings
from app.main import create_app

ORIGIN = {"Origin": "http://testserver"}


class Clock:
    def __init__(self, t: float = 1_800_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(security, "now", c)
    return c


@pytest.fixture
def app(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("KT_NO_DOTENV", "1")  # never read a developer .env for keys
    monkeypatch.delenv("AUTH_ALLOWED_ORIGINS", raising=False)
    settings = load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
                              "DB_PATH": str(tmp_path / "state" / "app.db")})
    return create_app(settings)


@pytest.fixture
def client(app):
    return TestClient(app)


def class6(**over):
    body = {
        "display_name": "கவின்", "class": 6, "school": "Govt High School, Madurai",
        "board": "TN_STATE_BOARD", "medium": "tamil", "talk_language": "tamil",
        "avatar": "leaf", "username": "kavin", "credential_type": "pin", "secret": "4826",
        "parent_pin": "9051", "parent_consent": True,
    }
    body.update(over)
    return body


def class9(**over):
    body = {
        "display_name": "Meena Kumar", "class": 9, "school": "Sri Vidya Matric School",
        "board": "TN_STATE_BOARD", "medium": "english", "talk_language": "tanglish",
        "avatar": "star", "username": "Meena", "credential_type": "password",
        "secret": "sunflower-77", "parent_pin": "9051", "parent_consent": True,
    }
    body.update(over)
    return body


@pytest.fixture
def family(client):
    """Two children on one family: Class 6 with a PIN, Class 9 with a password."""
    a = client.post("/api/profiles", json=class6(), headers=ORIGIN)
    assert a.status_code == 201, a.text
    b = client.post("/api/profiles", json=class9(), headers=ORIGIN)
    assert b.status_code == 201, b.text
    family_cookie = client.cookies.get("kt_family")
    client.cookies.clear()  # signed out, but still the family's own device (picker works)
    client.cookies.set("kt_family", family_cookie)
    return a.json(), b.json()
