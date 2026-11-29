"""Isolated-mode entry point for the admin CLI.

`python -I` drops the current directory from sys.path, so `python -I -m app.book` cannot find the
package. This wrapper adds the repo root explicitly and nothing else:

  python -I scripts/book.py ingest data/source/<book>.pdf --class 6 --medium en --term 1
  python -I scripts/book.py status | reindex | packs | eval

`python -m app.book ...` (without -I) runs the same CLI.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.book.__main__ import main  # noqa: E402

raise SystemExit(main())
