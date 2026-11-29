"""HTTP routes for the book brain (read-only: books are added by the admin CLI, never uploaded).

Mounted under /api. Every route needs a signed-in student, and a student only ever sees their own
class and the classes below it (for earlier-class basics). The server must never become a public
full-text copy of the textbooks, so passages are short and few.

GET  /api/topics?class=&medium=      topic cards for the student's class (default) or a lower one
GET  /api/topics/find?q=             3 closest topic cards for free speech
GET  /api/topics/{id}                one topic's pack
GET  /api/search?q=&k=&class=        up to 5 short passages
POST /api/doubt                      grounded doubt answer {"question", "stream"}; the class and
                                     medium come from the signed-in profile, never from the request

Every search-type response says which index answered: "full" (the admin built data/index from
the textbooks) or "packs-only" (a fresh clone: key ideas and short evidence quotes only).
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..auth import security as auth_security
from ..auth.errors import ApiError
from ..auth.store import Profile
from ..security.leakguard import get_guard
from ..security.limits import ai_guard, profile_limit
from ..topics import TopicsError, load_topics
from . import doubt as doubt_mod
from .index import get_retriever
from .store import BookStore, PackNotFound

log = logging.getLogger("kt.book")

router = APIRouter(dependencies=[Depends(auth_security.check_origin)])
_stores: dict = {}

PACKS_ONLY_NOTE = "full book search needs the admin to add the textbook"
LOWEST_CLASS = 6
MAX_HITS = 5
MAX_PASSAGE_CHARS = 300
# What a doubt reply may carry to the browser. Anything else (the withheld draft, the grounding
# report, provider names, timings, query rewrites) stays on the server.
_PUBLIC_FINAL = ("type", "answer", "grounded", "in_book", "pages", "nearest_topic", "error", "cached",
                 "index", "note")


def _data_dir(request: Request) -> Path:
    return Path(request.app.state.settings.data_dir)


def _store(request: Request) -> BookStore:
    d = str(_data_dir(request))
    if d not in _stores:
        _stores[d] = BookStore(Path(d))
    return _stores[d]


def _retriever(request: Request):
    return get_retriever(_data_dir(request))


def _require_retriever(request: Request):
    r = _retriever(request)
    if r is None:
        raise ApiError(503, "no_book", "The textbook search could not open just now.")
    return r


def _mode(r) -> dict:
    if r is None:
        return {"index": "none", "note": "no topic packs and no index yet"}
    if r.mode == "packs-only":
        return {"index": "packs-only", "note": PACKS_ONLY_NOTE}
    return {"index": "full"}


def allowed_class(profile: Profile, requested: Optional[int]) -> int:
    """The requested class if this student may see it (their own or lower), else their own."""
    if requested is None:
        return profile.klass
    if requested > profile.klass:
        raise ApiError(403, "class_not_allowed", "That class is not part of your profile.",
                       "அந்த வகுப்பு உங்கள் பாடத்தில் இல்லை.")
    return requested


class DoubtIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    stream: bool = False


@router.get("/topics")
def topics(request: Request, klass: Optional[int] = Query(None, alias="class", ge=6, le=10),
           medium: Optional[str] = Query(None, pattern="^(en|ta)$"),
           profile: Profile = Depends(profile_limit("topics", 60))) -> dict:
    wanted = allowed_class(profile, klass)
    try:
        items = load_topics(_data_dir(request) / "topics.json")
    except TopicsError as exc:
        log.error("data/topics.json is invalid: %s", str(exc)[:300])
        raise ApiError(500, "topics_unavailable", "The topic list could not be read.") from None
    items = [t for t in items if t.class_ == wanted]
    if medium is not None:
        items = [t for t in items if (t.medium or "en") == medium]
    body: dict = {"count": len(items), "topics": [t.model_dump(by_alias=True) for t in items]}
    if not items:
        body["note"] = "data/topics.json is not present yet" if not (_data_dir(request) / "topics.json").exists() \
            else "no topics for this filter"
    return body


@router.get("/topics/find")
def find_topics(request: Request, q: str = Query(min_length=1, max_length=300),
                klass: Optional[int] = Query(None, alias="class", ge=6, le=10),
                profile: Profile = Depends(profile_limit("topic_find", 30))) -> dict:
    wanted = allowed_class(profile, klass)
    t0 = time.perf_counter()
    r = _retriever(request)
    cards = _store(request).find_topics(r, q, k=3, klass=wanted)
    return {"query": q, "topics": cards, "ms": round((time.perf_counter() - t0) * 1000, 1), **_mode(r)}


@router.get("/topics/{topic_id}")
def topic_pack(request: Request, topic_id: str,
               profile: Profile = Depends(profile_limit("topic_pack", 30))) -> dict:
    missing = ApiError(404, "no_topic", "That topic was not found.")
    try:
        pack = _store(request).pack(topic_id)
    except PackNotFound:
        raise missing from None
    klass = pack.get("class")
    if klass is None:
        klass = (_store(request).by_id.get(topic_id) or {}).get("class")
    if klass is None or int(klass) > profile.klass:
        raise missing  # a higher class's pack looks exactly like a missing one
    return pack


@router.get("/search")
def search(request: Request, q: str = Query(min_length=1, max_length=300),
           k: int = Query(MAX_HITS, ge=1, le=MAX_HITS),
           klass: Optional[int] = Query(None, alias="class", ge=6, le=10),
           medium: Optional[str] = Query(None, pattern="^(en|ta)$"),
           profile: Profile = Depends(profile_limit("search", 20))) -> dict:
    classes = [allowed_class(profile, klass)] if klass is not None \
        else list(range(LOWEST_CLASS, profile.klass + 1))
    r = _require_retriever(request)
    hits = r.hybrid(q, k=k, classes=classes, medium=medium if r.mode == "full" else None)
    out = []
    for h in hits:
        c = r.chunk(h.chunk_id)
        text = c["text"]
        if len(text) > MAX_PASSAGE_CHARS:
            text = text[:MAX_PASSAGE_CHARS].rsplit(" ", 1)[0] + "…"
        out.append({"id": c["id"], "section_id": c["section_id"], "section_path": c["section_path"],
                    "printed_page": c["printed_page"], "class": c["class"], "type": c["type"],
                    "medium": c["medium"], "text": text})
    return {"query": q, "hits": out, **_mode(r)}


def public_final(event: dict, profile: Profile) -> dict:
    """Trim a final doubt event to the public fields and run the answer through the leak guard."""
    out = {key: event[key] for key in _PUBLIC_FINAL if key in event}
    if out.get("answer"):
        out["answer"], _ = get_guard().filter(out["answer"], profile.talk_language)
    return out


@router.post("/doubt")
def doubt(request: Request, body: DoubtIn, profile: Profile = Depends(ai_guard("doubt", 10))):
    r = _require_retriever(request)
    store = _store(request)

    def lookup(chunk_id: str):
        t = store.topic_for_chunk(r.chunk(chunk_id))
        return store.card(t) if t else None

    medium = None
    if r.mode == "full":
        medium = "ta" if profile.medium == "tamil" else "en"
        if not r.hybrid(body.question, k=1, klass=profile.klass, medium=medium):
            medium = None  # this class has no book in that medium yet: search what there is
    kw = {"klass": profile.klass, "medium": medium}
    if not body.stream:
        result = doubt_mod.answer(r, body.question, topic_lookup=lookup, **kw)
        seen = result.get("retrieval") or {}
        return {**public_final({**result, **_mode(r)}, profile),
                "retrieval": {"chunk_ids": seen.get("chunk_ids", []), "confident": seen.get("confident", False)}}

    def sse():
        for ev in doubt_mod.answer_events(r, body.question, topic_lookup=lookup, **kw):
            # Draft pieces ("delta") arrive before the grounding check, so they are never sent.
            if ev["type"] == "final":
                data = public_final({**ev, **_mode(r)}, profile)
            elif ev["type"] == "retrieval":
                data = {"type": "retrieval", "chunk_ids": ev["chunk_ids"], "confident": ev["confident"]}
            else:
                continue
            yield f"event: {data['type']}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})
