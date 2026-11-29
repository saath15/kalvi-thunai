"""Render the fixed lines in data/phrases.json to cached clips (data/cache/tts/).

    python -m app.voice.prerender            render every fixed line not cached yet
    python -m app.voice.prerender --dry-run  list what would be rendered, no calls
    python -m app.voice.prerender --gemini   the same lines in the Gemini reading voice (Aoede),
                                             owner only: KT_GEMINI_ADULT_TEST=1 and GEMINI_API_KEY

Templates ({name}, {topic} ...) are skipped: they are filled at run time. Needs SARVAM_API_KEY;
without it the script prints "key not set" and exits with status 0 without calling anything.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import sys
import time

from .. import provider, usage
from ..config import load_settings
from .phrases import PhrasesError, load_phrases
from .session import default_tts, phrases_path
from .tts import TTSError, split_sentences


def _sync_clips(tts, sentences: list[str], clips_dir) -> None:
    """Copy the rendered fixed-line clips into data/clips/ (committed), so a fresh clone with no
    key still speaks them. Only fixed lines go there; stories and answers stay in the cache."""
    clips_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for sentence in sentences:
        src = tts.cache_path(sentence)
        dst = clips_dir / src.name
        if src.exists() and not dst.exists():
            shutil.copy2(src, dst)
            copied += 1
    print(f"{copied} clip(s) copied to {clips_dir.name}/ ({len(sentences)} fixed sentences)")


async def _render(dry_run: bool, gemini: bool = False) -> int:
    settings = load_settings(load_dotenv_file=True)
    if gemini:  # the owner's own switch, as in app/provider.py; nothing a student says is sent
        if os.environ.get("KT_GEMINI_ADULT_TEST") != "1" or not settings.gemini_api_key:
            print("Gemini voice: set KT_GEMINI_ADULT_TEST=1 and GEMINI_API_KEY. Nothing rendered.")
            return 0
        provider.use_gemini(True)
    try:
        phrases = load_phrases(phrases_path(settings))
    except PhrasesError as exc:
        print(f"phrases.json is invalid: {exc}", file=sys.stderr)
        return 1
    usage.configure(settings.log_dir, settings.sarvam_budget_inr)  # spend goes to logs/usage.jsonl
    tts = default_tts(settings)
    fixed = [s for p in phrases.values() if not p.template for s in split_sentences(p.ta)]
    todo = [
        (p.id, s)
        for p in phrases.values()
        if not p.template
        for s in split_sentences(p.ta)
        if not tts.is_cached(s)
    ]
    skipped = [p.id for p in phrases.values() if p.template]
    print(f"{len(todo)} sentence(s) to render, {len(skipped)} template(s) skipped")
    if dry_run:
        return 0
    if not todo:
        _sync_clips(tts, fixed, settings.data_dir / "clips")
        return 0
    if not tts.available:
        print(f"key not set: {'GEMINI_API_KEY' if gemini else 'SARVAM_API_KEY'}. Nothing rendered.")
        return 0
    failed = 0
    for pid, sentence in todo:
        t0 = time.monotonic()
        try:
            pcm = await tts.synth(sentence)
        except TTSError as exc:
            failed += 1
            print(f"  {pid}: failed ({exc.code})")
            continue
        ms = (time.monotonic() - t0) * 1000
        print(f"  {pid}: {len(pcm) / 2 / tts.sample_rate:.2f} s of audio in {ms:.0f} ms")
    await tts.aclose()
    _sync_clips(tts, fixed, settings.data_dir / "clips")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.voice.prerender")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--gemini", action="store_true", help="render in the Gemini reading voice")
    args = parser.parse_args(argv)
    return asyncio.run(_render(args.dry_run, args.gemini))


if __name__ == "__main__":
    raise SystemExit(main())
