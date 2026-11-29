"""No page and no spoken line may promise something "later": the app either does it or does not show it."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BANNED = re.compile(r"coming soon|available soon|not yet available|not available yet|to be added|\bsoon you\b|"
                    r"not (?:loaded|ready) yet|server yet|விரைவில் வரும்", re.I)


def test_no_placeholder_promises_in_pages_or_server_lines():
    files = [*(ROOT / "frontend" / "src").rglob("*.ts*"), *(ROOT / "app").rglob("*.py"),
             *(ROOT / "app").rglob("*.json"), *(ROOT / "static").rglob("*.json")]
    found = []
    for f in files:
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if BANNED.search(line):
                found.append(f"{f.relative_to(ROOT).as_posix()}:{n}: {line.strip()[:90]}")
    assert not found, "\n".join(found)
