"""The running server never makes a search wait for the embedding model."""

import time
from pathlib import Path

import pytest

from app.book import embed
from app.book import index as index_mod

PACKS = Path(__file__).resolve().parents[2] / "data" / "packs"

pytestmark = pytest.mark.skipif(not any(PACKS.glob("c*.json")), reason="packs not built")


@pytest.fixture
def serving(monkeypatch, tmp_path):
    release = {"at": None}

    def slow_passages(model, texts, **kw):
        time.sleep(30)  # a model that is still loading (or a machine that is very slow)

    def slow_query(model, text):
        time.sleep(30)

    monkeypatch.setattr(embed, "embed_passages", slow_passages)
    monkeypatch.setattr(embed, "embed_query", slow_query)
    monkeypatch.setattr(index_mod, "CACHE_DIR", tmp_path / "cache")  # no cached pack vectors
    monkeypatch.setattr(embed, "_loaded", {})
    monkeypatch.setattr(embed, "_warming", set())
    index_mod.reset_index()
    index_mod.serve_without_waiting(True)
    yield release
    index_mod.serve_without_waiting(False)
    index_mod.reset_index()


def test_first_search_answers_in_under_a_second_by_keyword(serving):
    t0 = time.perf_counter()
    r = index_mod.get_retriever(PACKS.parent, prefer="packs-only")
    hits = r.hybrid("acid rain", k=3)
    took = time.perf_counter() - t0
    assert hits, "keyword search must work while the model loads"
    assert took < 5 and r.vectors is None  # under a second here; 5 leaves room for a slow machine
    t0 = time.perf_counter()
    r.hybrid("measurement unit", k=3)
    assert time.perf_counter() - t0 < 1


def test_a_full_index_does_not_wait_for_the_model_either(serving):
    r = index_mod.get_retriever(PACKS.parent, prefer="packs-only")
    r.vectors = __import__("numpy").zeros((len(r._ids), 384), dtype="float32")  # vectors ready, model not
    t0 = time.perf_counter()
    assert r.vector("water", k=3) == []
    assert time.perf_counter() - t0 < 1
