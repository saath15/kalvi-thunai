"""Book figure routes (signed-in student, own class or lower). The figures are built locally by
`python -m app.book.ingest` into data/figures/ and never committed.

GET /api/figures?page=&class=&subject=&medium=   {"available", "figures": [{url, page, n}]}
GET /api/figures/{book_id}/{file}                one figure (image/webp)
GET /api/book/units?class=&medium=&subject=       every unit of a class book (with or without a pack)
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from ..auth import security as auth_security
from ..auth.errors import ApiError
from ..auth.store import Profile
from ..security.limits import profile_limit
from .api import allowed_class
from .booktree import SUBJECTS, BookTree
from .figures import figure_url, figures_for
from .store import BookStore

router = APIRouter(dependencies=[Depends(auth_security.check_origin)])
_BOOK = re.compile(r"^c(\d{2})-[a-z]{3}-(en|ta)(-t[1-3])?$")
_FILE = re.compile(r"^\d{1,4}-\d{1,3}\.webp$")
_MEDIUM = {"english": "en", "tamil": "ta"}


def _root(request: Request) -> Path:
    return Path(request.app.state.settings.data_dir) / "figures"


@router.get("/api/figures")
def page_figures(request: Request, page: int = Query(ge=1, le=999),
                 klass: Optional[int] = Query(None, alias="class", ge=6, le=10),
                 subject: str = Query("science", max_length=20),
                 medium: Optional[str] = Query(None, pattern="^(en|ta)$"),
                 profile: Profile = Depends(profile_limit("figures", 120))) -> dict:
    want = allowed_class(profile, klass)
    if subject not in SUBJECTS:
        raise ApiError(400, "bad_subject", "Unknown subject.")
    root = _root(request)
    if not root.exists():
        return {"available": False, "figures": [], "reason": "the book figures are not built on this server"}
    tree = BookTree(Path(request.app.state.settings.data_dir))
    books = tree.books_for(want, medium or _MEDIUM.get(profile.medium, "en"), subject)
    out = []
    for book in books:
        for f in figures_for(book["book_id"], page, root):
            out.append({"url": figure_url(book["book_id"], f["file"]), "page": f["page"], "n": f["n"],
                        "book_id": book["book_id"]})
        if out:
            break
    return {"available": True, "class": want, "subject": subject, "page": page, "figures": out}


@router.get("/api/figures/{book_id}/{file}")
def figure_file(request: Request, book_id: str, file: str,
                profile: Profile = Depends(profile_limit("figure_file", 240))) -> FileResponse:
    m = _BOOK.match(book_id)
    if not m or not _FILE.match(file):
        raise ApiError(404, "no_figure", "That figure was not found.")
    allowed_class(profile, int(m.group(1)))
    root = _root(request).resolve()
    path = (root / book_id / file).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ApiError(404, "no_figure", "That figure was not found.")
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})


_stores: dict[str, BookStore] = {}


@router.get("/api/book/units")
def book_units(request: Request, klass: Optional[int] = Query(None, alias="class", ge=6, le=10),
               medium: Optional[str] = Query(None, pattern="^(en|ta)$"),
               subject: str = Query("science", max_length=20),
               profile: Profile = Depends(profile_limit("book_units", 60))) -> dict:
    """Every unit of the class book from data/booktree.json, including units with no pack."""
    want = allowed_class(profile, klass)
    if subject not in SUBJECTS:
        raise ApiError(400, "bad_subject", "Unknown subject.")
    data_dir = Path(request.app.state.settings.data_dir)
    tree = BookTree(data_dir)
    key = str(data_dir)
    if key not in _stores:
        _stores[key] = BookStore(data_dir)
    packed = {(t.get("class"), str(t.get("chapter")), t.get("subject", "science"))
              for t in _stores[key].topics}
    units = [{"unit_no": u["no"], "title": u["title"], "page": u["page"],
              "term": b.get("term"), "has_pack": (want, str(u["no"]), subject) in packed}
             for b, u in tree.units(want, medium or _MEDIUM.get(profile.medium, "en"), subject)]
    have = set(tree.subjects(want))
    return {"class": want, "subject": subject, "units": units,
            "subjects": [{"subject": s, "available": s in have} for s in SUBJECTS]}
