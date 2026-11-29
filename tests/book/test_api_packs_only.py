"""A fresh clone has the committed packs but no data/index: search, topic search and doubt answers
must still work from the packs alone, need no key, and say which index answered."""

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.book import index as index_mod
from app.config import load_settings
from app.main import create_app

from ..helpers import ORIGIN, sign_up

DATA = Path(__file__).resolve().parents[2] / "data"
HAS_PACKS = (DATA / "topics.json").exists() and any((DATA / "packs").glob("c*.json"))

pytestmark = pytest.mark.skipif(not HAS_PACKS, reason="data/packs and data/topics.json not built yet")


@pytest.fixture(scope="module")
def fresh_clone(tmp_path_factory):
    """Copy only what git ships (topics.json + packs) into an empty data dir."""
    d = tmp_path_factory.mktemp("clone") / "data"
    d.mkdir()
    shutil.copy(DATA / "topics.json", d / "topics.json")
    shutil.copytree(DATA / "packs", d / "packs")
    index_mod.reset_index()
    settings = load_settings({"DATA_DIR": str(d), "LOG_DIR": str(d.parent / "logs")})
    return sign_up(TestClient(create_app(settings)), klass=8)


def test_no_index_dir_in_the_clone(fresh_clone):
    settings = fresh_clone.app.state.settings
    assert not (Path(settings.data_dir) / "index").exists()


def test_topics_and_pack(fresh_clone):
    body = fresh_clone.get("/api/topics").json()
    assert body["count"] >= 5
    first = body["topics"][0]
    pack = fresh_clone.get(f"/api/topics/{first['id']}").json()
    assert pack["key_ideas"] and pack["provenance"]["needs_proofreading"] is True
    for idea in pack["key_ideas"]:
        assert idea["chunk_id"] and idea["page"] >= 1
        assert len(idea["evidence"].split()) <= 30


def test_search_falls_back_to_packs(fresh_clone):
    body = fresh_clone.get("/api/search", params={"q": "acid rain", "k": 3}).json()
    assert body["index"] == "packs-only"
    assert "admin" in body["note"]
    assert body["hits"]
    assert all(h["type"] == "key-idea" for h in body["hits"])


def test_class_filter(fresh_clone):
    body = fresh_clone.get("/api/search", params={"q": "measurement unit", "class": 8}).json()
    assert body["hits"] and all(h["class"] == 8 for h in body["hits"])


def test_topic_find_from_tanglish(fresh_clone):
    body = fresh_clone.get("/api/topics/find", params={"q": "acid rain eppadi varudhu"}).json()
    assert body["index"] == "packs-only"
    assert body["topics"], body


def test_doubt_without_keys_is_honest(fresh_clone):
    body = fresh_clone.post("/api/doubt", json={"question": "acid rain eppadi varudhu"}, headers=ORIGIN).json()
    assert body["index"] == "packs-only"
    # no LLM key in tests: either an honest out-of-book reply or a clear "llm unavailable"
    assert body.get("answer") is None or "புத்தக" in body["answer"]
    if body.get("error"):
        assert body["error"] == "ai_unavailable"  # a code, never a provider's message
    for internal in ("guard", "withheld_answer", "provider", "reason", "total_ms", "rewritten_query"):
        assert internal not in body and internal not in body["retrieval"], internal
    assert body["retrieval"]["chunk_ids"]


def test_no_upload_route(fresh_clone):
    paths = {getattr(r, "path", "") for r in fresh_clone.app.routes}
    assert not any("upload" in p or "ingest" in p for p in paths)


def test_passages_are_short_and_carry_no_ranking_internals(fresh_clone):
    body = fresh_clone.get("/api/search", params={"q": "acid rain"}).json()
    assert 0 < len(body["hits"]) <= 5
    for hit in body["hits"]:
        assert len(hit["text"]) <= 301 and "score" not in hit and "via" not in hit
    assert "model" not in body and "expansion" not in body
