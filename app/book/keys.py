"""Provider keys for the build scripts and the doubt endpoint.

Values never leave this module except as the return of `get_key`, and nothing here prints or logs
them. Lookup order: the process environment, then a dotenv file (KT_DOTENV if set, else the repo's
own .env). A missing key returns None so callers can fall back to the other provider or skip.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from ..config import ROOT

KEY_NAMES = ("SARVAM_API_KEY", "GEMINI_API_KEY")


def dotenv_path() -> Path:
    override = (os.environ.get("KT_DOTENV") or "").strip()
    return Path(override) if override else ROOT / ".env"


@lru_cache(maxsize=4)
def _dotenv_values(path: str) -> dict:
    p = Path(path)
    if not p.is_file():
        return {}
    try:
        from dotenv import dotenv_values
    except ImportError:
        return {}
    return {k: v for k, v in dotenv_values(p).items() if k in KEY_NAMES}


def get_key(name: str, *, read_dotenv: bool = True) -> Optional[str]:
    """Return the key value or None. Never print the result."""
    if name not in KEY_NAMES:
        raise ValueError(f"unknown key name {name}")
    value = (os.environ.get(name) or "").strip()
    if not value and read_dotenv and os.environ.get("KT_NO_DOTENV") != "1":
        value = (_dotenv_values(str(dotenv_path())).get(name) or "").strip()
    return value or None


def key_presence(*, read_dotenv: bool = True) -> dict[str, bool]:
    return {
        "sarvam": get_key("SARVAM_API_KEY", read_dotenv=read_dotenv) is not None,
        "gemini": get_key("GEMINI_API_KEY", read_dotenv=read_dotenv) is not None,
    }
