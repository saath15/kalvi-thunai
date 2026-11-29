"""Gated retrieval eval on real data. The full-index part is skipped when data/index is absent
(fresh clone); the packs-only part runs whenever the committed packs exist."""

from pathlib import Path

import pytest

from app.book import evaluate
from app.book.index import BookIndex, PackIndex

DATA = Path(__file__).resolve().parents[2] / "data"
HAS_INDEX = (DATA / "index" / "meta.json").exists()
HAS_PACKS = any((DATA / "packs").glob("c*.json"))
HAS_GOLD = any((DATA / "eval").glob("gold_*.json"))


@pytest.mark.skipif(not (HAS_INDEX and HAS_GOLD), reason="full index or gold labels absent")
def test_full_index_fused_recall_at_5():
    idx = BookIndex(DATA / "index")
    classes = {d["class"] for d in idx.docs.values()}
    qs = [q for q in evaluate.load_queries() if q["class"] in classes]
    res = evaluate.run_one(idx, qs)
    fused = res["groups"]["all"]["fused"]
    assert fused["n"] >= 100
    assert fused["recall@5"] >= 0.85, fused
    assert res["vector_ms_median"] < 60


@pytest.mark.skipif(not (HAS_PACKS and HAS_GOLD), reason="packs or gold labels absent")
def test_packs_only_mode_is_useful():
    idx = PackIndex(DATA / "packs")
    classes = {d["class"] for d in idx.docs.values()}
    covered = {d["section_id"] for d in idx.docs.values()}
    qs = [q for q in evaluate.load_queries() if q["class"] in classes and q["gold"][0] in covered]
    res = evaluate.run_one(idx, qs)
    fused = res["groups"]["all"]["fused"]
    assert fused["n"] >= 50
    assert fused["recall@5"] >= 0.6, fused
