"""Temp database + temp topic catalog with opaque ids and placeholder titles (no lesson content)."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.config import load_settings
from app.main import create_app
from app.progress.store import ProgressStore

from ..auth.conftest import ORIGIN, class6, class9

DAY = 86400.0
A_SECRET, B_SECRET = "mango-tree-8", "sunflower-77"


def _topic(tid, klass, page, n_ideas=4, medium=None, prereqs=()):
    t = {"id": tid, "title_en": f"Title {tid}", "title_ta": f"தலைப்பு {tid}", "class": klass,
         "chapter": 1, "page": page, "section_id": f"sec-{tid}", "prerequisites": list(prereqs),
         "key_ideas": [{"id": f"{tid}-i{k}", "en": f"Idea {tid}-{k}", "ta": f"கருத்து {tid}-{k}",
                        "probe_ta": "கேள்வி?", "terms": ["term"], "page": page + k}
                       for k in range(1, n_ideas + 1)]}
    if medium:
        t["medium"] = medium
    return t


TOPICS = [_topic("t8a", 8, 10, medium="ta"), _topic("t8b", 8, 20, medium="ta"),
          _topic("t8c", 8, 30, medium="ta"), _topic("t8e", 8, 40, medium="en"),
          _topic("t6a", 6, 50), _topic("t9a", 9, 60, medium="en"), _topic("t9b", 9, 70, medium="en")]
LOWER_PACK = {"id": "c6-pack-x", "section_id": "c6-sec-x", "title_en": "Lower Title X",
              "title_ta": "கீழ் தலைப்பு X", "class": 6, "page": 5, "key_ideas": []}


@pytest.fixture
def data_dir(tmp_path):
    d = tmp_path / "data"
    (d / "packs").mkdir(parents=True)
    (d / "topics.json").write_text(json.dumps({"topics": TOPICS}, ensure_ascii=False), encoding="utf-8")
    (d / "packs" / "c6-pack-x.json").write_text(json.dumps(LOWER_PACK, ensure_ascii=False),
                                                 encoding="utf-8")
    return d


@pytest.fixture
def app(tmp_path, data_dir, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    monkeypatch.delenv("AUTH_ALLOWED_ORIGINS", raising=False)
    settings = load_settings({"DATA_DIR": str(data_dir), "LOG_DIR": str(tmp_path / "logs"),
                              "DB_PATH": str(tmp_path / "state" / "app.db")})
    return create_app(settings)


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def conn(app):
    c = dbmod.connect(app.state.settings.db_file)
    yield c
    c.close()


@pytest.fixture
def family(client):
    """Child A: Class 8 Tamil medium. Child B: Class 9 English medium. Signed out afterwards."""
    a = client.post("/api/profiles", json=class6(**{"class": 8, "credential_type": "password",
                                                     "secret": A_SECRET}), headers=ORIGIN)
    b = client.post("/api/profiles", json=class9(), headers=ORIGIN)
    assert a.status_code == 201 and b.status_code == 201
    client.post("/api/logout", headers=ORIGIN)
    client.cookies.clear()
    return a.json(), b.json()


def login(client, username, secret):
    client.cookies.clear()
    r = client.post("/api/login", json={"username": username, "secret": secret}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    return r.json()


def lesson(store, pid, topic, results, start, minutes=10.0):
    sid = store.start_session(pid, topic, now=start)
    for idea, status in results:
        store.record_idea(sid, idea, status, now=start + 60)
    store.end_session(sid, now=start + minutes * 60)
    return sid


@pytest.fixture
def now():
    return time.time()


__all__ = ["ORIGIN", "DAY", "login", "lesson", "ProgressStore", "TOPICS"]
