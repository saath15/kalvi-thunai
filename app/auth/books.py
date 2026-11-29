"""Adapter from the admin routes to the book owner's helpers.

Textbooks are admin-managed: only the owner adds books. The book pipeline lives in app/book and
is owned elsewhere; this module only calls its helpers if they exist:

    app.book.admin.list_books(data_dir: Path) -> list[dict]
    app.book.admin.reindex(data_dir: Path, book_id: str | None = None) -> dict

When the module or a function is missing, the admin API says so honestly (an empty list with a
note, or 501). Nothing here invents book data.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Callable, Optional

NOT_AVAILABLE = "book admin helpers are not available on this server (app.book.admin)"


def _helper(name: str) -> Optional[Callable]:
    try:
        mod = importlib.import_module("app.book.admin")
    except ImportError:
        return None
    fn = getattr(mod, name, None)
    return fn if callable(fn) else None


def list_books(data_dir: Path) -> tuple[list[dict], Optional[str]]:
    """(books, note). note is set when the helpers are missing."""
    fn = _helper("list_books")
    if fn is None:
        return [], NOT_AVAILABLE
    books = fn(Path(data_dir))
    return [dict(b) for b in (books or [])], None


def reindex(data_dir: Path, book_id: Optional[str]) -> Optional[dict]:
    """The helper's result, or None when there is no helper."""
    fn = _helper("reindex")
    if fn is None:
        return None
    result = fn(Path(data_dir), book_id)
    return dict(result) if isinstance(result, dict) else {"result": result}
