"""One log line whenever a student's stored talk language changes, with where the change came from.
No words of the conversation are kept: only the profile id, the old and new choice and the source."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from .telemetry import log_turn

log = logging.getLogger("kt.language")


def changed(log_dir: Optional[Path], profile_id: Optional[int], old: Optional[str], new: str, source: str) -> None:
    if old == new or log_dir is None:
        return
    try:
        log_turn(Path(log_dir), event="talk_language_changed", profile=profile_id, old=old, new=new, source=source)
    except OSError:
        log.warning("language audit line not written")
