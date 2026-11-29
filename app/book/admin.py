"""Read-only admin helpers for a later Library screen (and the auth backend's admin routes).

Books are admin-managed: the owner ingests them with the CLI. There is deliberately no upload
endpoint. These helpers only read the per-book status files, the manifest, the pack index and
the last eval result; `reindex` rebuilds the local search index from books already ingested.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from ..config import ROOT
from .ingest import read_json


def _paths(data_dir: Path) -> dict:
    d = Path(data_dir)
    return {"books": d / "book", "manifest": d / "source" / "MANIFEST.json",
            "topics": d / "topics.json", "index": d / "index" / "meta.json",
            "eval": d / "eval" / "last_eval.json", "packs": d / "packs"}


def list_books(data_dir: Path = ROOT / "data") -> list[dict]:
    p = _paths(data_dir)
    manifest = {b["id"]: b for b in (read_json(p["manifest"], {}) or {}).get("books", [])}
    evals = (read_json(p["eval"], {}) or {}).get("per_book", {})
    packs: dict[str, int] = {}
    for f in p["packs"].glob("c*.json"):
        pk = read_json(f, {}) or {}
        packs[pk.get("book_id", "?")] = packs.get(pk.get("book_id", "?"), 0) + 1
    out = []
    ids = set(manifest)
    if p["books"].exists():
        ids |= {d.name for d in p["books"].iterdir() if (d / "status.json").exists()}
    for bid in sorted(ids):
        st = read_json(p["books"] / bid / "status.json", {}) or {}
        m = manifest.get(bid, {})
        out.append({
            "id": bid,
            "title": st.get("title") or m.get("filename"),
            "class": st.get("class", m.get("class")), "subject": "science",
            "medium": st.get("medium", m.get("medium")), "term": st.get("term", m.get("term")),
            "status": st.get("state") or ("pending" if m.get("verification", {}).get("result") == "verified"
                                          else "failed" if m else "pending"),
            "pages": st.get("pages", m.get("page_count")), "sections": st.get("sections"),
            "chunks": st.get("chunks"), "packs": packs.get(bid, 0),
            "eval_score": evals.get(bid, {}).get("recall@5"),
            "verification": m.get("verification", {}).get("result"),
            "edition": m.get("edition"), "updated_at": st.get("updated_at"),
            "reason": st.get("reason"),
        })
    return out


def status(data_dir: Path = ROOT / "data") -> dict:
    p = _paths(data_dir)
    topics = read_json(p["topics"], {}) or {}
    meta = read_json(p["index"])
    return {
        "books": list_books(data_dir),
        "index": {"mode": "full" if meta else "packs-only",
                  "built_at": (meta or {}).get("built_at"),
                  "searchable_chunks": (meta or {}).get("searchable_chunks")},
        "topics": topics.get("count", 0), "other_packs": len(topics.get("other_packs", [])),
        "last_eval": (read_json(p["eval"], {}) or {}).get("summary"),
    }


def reindex(data_dir: Path = ROOT / "data", book_id: Optional[str] = None) -> dict:
    """Rebuild data/index from the books already ingested (book_id is accepted for the API shape;
    the index is always rebuilt whole so the books stay merged)."""
    if Path(data_dir).resolve() != (ROOT / "data").resolve():
        raise ValueError("reindex only runs on the app's own data directory")
    from .build import reindex as _reindex

    meta = _reindex(log=lambda *_: None)
    return {"started": True, "finished": True, "books": len(meta["books"]),
            "searchable_chunks": meta["searchable_chunks"], "built_at": meta["built_at"]}
