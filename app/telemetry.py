"""Per-turn latency log: one JSON object per line in logs/sessions.jsonl.

Only timings and state names go in here. Never transcripts of a child's voice beyond what a
phase explicitly needs, and never any key value.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def log_turn(log_dir: Path, **fields: Any) -> dict[str, Any]:
    """Append one record (with a UTC timestamp) and return it."""
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **fields}
    log_dir.mkdir(parents=True, exist_ok=True)
    with (log_dir / "sessions.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record
