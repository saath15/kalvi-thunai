"""Sarvam Document AI fallback for Tamil pages whose embedded text is garbled (legacy fonts).

Pages are split into jobs of at most 10 pages, submitted with client.doc_ai.parse
(POST /doc-ai/v1/job/parse, language ta-IN, output md), polled, and the ZIP from the
download URL is cached raw under data/source/parsed/ (git-ignored). A cached job is never
re-submitted. Requests are paced to stay under 10 per minute.
"""

from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import fitz
import httpx

from ..config import ROOT
from .keys import get_key

PARSED_DIR = ROOT / "data" / "source" / "parsed"
MAX_PAGES = 10
MIN_INTERVAL = 6.5  # seconds between API requests (10/min limit)

_last = [0.0]


def _pace() -> None:
    wait = _last[0] + MIN_INTERVAL - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.monotonic()


def _split(pdf: Path, pages: list[int], out: Path) -> None:
    src = fitz.open(pdf)
    dst = fitz.open()
    for p in pages:
        dst.insert_pdf(src, from_page=p, to_page=p)
    dst.save(out)


def parse_pages(pdf: Path, pages: list[int], log=print) -> dict[int, str]:
    """Return {pdf_page_index: markdown}. Uses the cache; calls Sarvam only for new jobs."""
    key = get_key("SARVAM_API_KEY")
    PARSED_DIR.mkdir(parents=True, exist_ok=True)
    result: dict[int, str] = {}
    groups = [sorted(pages)[i:i + MAX_PAGES] for i in range(0, len(pages), MAX_PAGES)]
    for group in groups:
        tag = f"{pdf.stem}_p{group[0]:03d}-{group[-1]:03d}_{len(group)}"
        cache = PARSED_DIR / f"{tag}.json"
        if cache.exists():
            result.update({int(k): v for k, v in json.loads(cache.read_text(encoding="utf-8")).items()})
            continue
        if key is None:
            log(f"skip Doc AI for {tag}: SARVAM_API_KEY not set")
            continue
        from sarvamai import SarvamAI

        client = SarvamAI(api_subscription_key=key)
        part = PARSED_DIR / f"{tag}.pdf"
        _split(pdf, group, part)
        _pace()
        with part.open("rb") as fh:
            job = client.doc_ai.parse(file=[(part.name, fh, "application/pdf")], language="ta-IN",
                                      output_format="md", content_type="printed")
        job_id = job.job_id
        status = None
        for _ in range(120):
            time.sleep(5)
            _pace()
            st = client.doc_ai.get_status(job_id)
            status = getattr(st, "job_state", None) or getattr(st, "status", None)
            if str(status).lower() in {"completed", "partially_completed", "failed", "rejected"}:
                break
        if str(status).lower() not in {"completed", "partially_completed"}:
            log(f"Doc AI job for {tag} ended as {status}")
            continue
        _pace()
        url = client.doc_ai.get_download_url(job_id)
        blob = httpx.request(url.method or "GET", url.url, headers=dict(url.headers or {}),
                             timeout=120).content
        (PARSED_DIR / f"{tag}.zip").write_bytes(blob)
        pages_md = _pages_from_zip(blob, group)
        cache.write_text(json.dumps({str(k): v for k, v in pages_md.items()}, ensure_ascii=False,
                                    indent=1), encoding="utf-8")
        result.update(pages_md)
    return result


def _pages_from_zip(blob: bytes, group: list[int]) -> dict[int, str]:
    """Split the job's markdown back into pages (page breaks or per-page files)."""
    zf = zipfile.ZipFile(io.BytesIO(blob))
    mds = sorted(n for n in zf.namelist() if n.endswith(".md"))
    texts = [zf.read(n).decode("utf-8", "replace") for n in mds]
    if len(texts) == len(group):
        return dict(zip(group, texts))
    joined = "\n".join(texts)
    for sep in ("\n---\n", "<!-- page", "\f"):
        parts = [p for p in joined.split(sep) if p.strip()]
        if len(parts) == len(group):
            return dict(zip(group, parts))
    return {group[0]: joined}
