"""Render the same friend lines with several Sarvam voices so a person can pick one by ear.

    KT_LIVE=1 python scripts/voice_bakeoff.py            (add --dry-run to see the plan and cost)

Writes docs/voice-bakeoff.html and docs/voice-bakeoff/*.mp3 (both git-ignored, local only). Spend
is capped at CAP_INR, estimated from the published price before any call, and logged to the
usage meter. Model, speaker, language and price facts: docs.sarvam.ai, read 28 Nov 2026
(bulbul:v4-flash 2 rupees per 1,000 characters, bulbul:v3 3 rupees; pace 0.5-2.0, temperature
0.01-1.0 on both). v4-flash offers only ad, suspense and narration personas for Tamil, so the
conversational candidates for Tamil are the multilingual v3 speakers.
"""

from __future__ import annotations

import argparse
import html
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CAP_INR = 4.0
PRICE_PER_1K = {"bulbul:v3": 3.0, "bulbul:v4-flash": 2.0}

LINES = {
    "ta1": ("ta-IN", "Tamil", "ஐயோ கவ்யா, பரீட்சையை நினைச்சு பயப்படாதே, நான் இருக்கேன்!"),
    "mix1": ("ta-IN", "Tanglish", "ஐயோ Kavya, exam பத்தி tension ஆகாத, நான் இருக்கேன்ல!"),
    "en1": ("en-IN", "English", "Okay, so think of it like your mom's pressure cooker, right?"),
    "en2": ("en-IN", "English", "Hey Kavya, rough day? Take a breath, we'll do just one small thing together."),
}

# (model, speaker, note, line ids, pace, temperature)
PLAN = [
    ("bulbul:v4-flash", "gokul_ta_narration", "TODAY'S VOICE (narration), for comparison", ["ta1", "mix1"], 1.0, None),
    ("bulbul:v3", "ishita", "v3, female, recommended for Tamil and Indian English", ["ta1", "mix1", "en2"], 1.0, None),
    ("bulbul:v3", "ritu", "v3, female, recommended for Tamil", ["ta1", "mix1", "en2"], 1.0, None),
    ("bulbul:v3", "ratan", "v3, male, recommended for Tamil and Indian English", ["ta1", "mix1", "en2"], 1.0, None),
    ("bulbul:v3", "rohan", "v3, male, recommended for Tamil", ["ta1", "mix1", "en2"], 1.0, None),
    ("bulbul:v3", "ishita", "same voice, a little faster", ["mix1"], 1.1, None),
    ("bulbul:v3", "ishita", "same voice, more expressive (temperature 0.9)", ["mix1"], 1.0, 0.9),
    ("bulbul:v3", "ratan", "same voice, a little faster", ["mix1"], 1.1, None),
    ("bulbul:v4-flash", "aparna_en_companion", "v4-flash companion persona (also tried on Tanglish)", ["mix1", "en1", "en2"], 1.0, None),
    ("bulbul:v4-flash", "shalini_en_companion", "v4-flash companion persona", ["en1", "en2"], 1.0, None),
    ("bulbul:v4-flash", "dev_en_conversational", "v4-flash conversational persona", ["en1", "en2"], 1.0, None),
    ("bulbul:v4-flash", "roopa_en_conversational", "v4-flash conversational persona", ["en1"], 1.0, None),
]


def cost(model: str, chars: int) -> float:
    return PRICE_PER_1K[model] * chars / 1000.0


def planned_cost() -> float:
    return sum(cost(model, len(LINES[i][2])) for model, _s, _n, ids, _p, _t in PLAN for i in ids)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    total = planned_cost()
    clips = sum(len(p[3]) for p in PLAN)
    print(f"{clips} clips, estimated {total:.2f} rupees (cap {CAP_INR:.2f})")
    if total > CAP_INR:
        print("over the cap: trim PLAN")
        return 1
    if args.dry_run:
        return 0
    if os.environ.get("KT_LIVE") != "1":
        print("this spends credit: set KT_LIVE=1")
        return 1

    import httpx

    from app import usage
    from app.config import load_settings

    settings = load_settings(load_dotenv_file=True)
    if not settings.sarvam_api_key:
        print("key not set: SARVAM_API_KEY")
        return 1
    meter = usage.configure(settings.log_dir, settings.sarvam_budget_inr)
    out = ROOT / "docs" / "voice-bakeoff"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    spent = 0.0
    with httpx.Client(base_url=settings.sarvam_base_url, timeout=30) as http:
        http.headers.update({"api-subscription-key": settings.sarvam_api_key})
        for n, (model, speaker, note, ids, pace, temperature) in enumerate(PLAN):
            for line_id in ids:
                language, label, text = LINES[line_id]
                body = {"text": text, "language_code": language, "model": model, "speaker": speaker,
                        "pace": pace, "output_audio_codec": "mp3", "speech_sample_rate": 24000}
                if temperature is not None:
                    body["temperature"] = temperature
                name = f"{n:02d}-{speaker}-{line_id}.mp3"
                row = {"model": model, "speaker": speaker, "note": note, "label": label, "text": text,
                       "language": language, "pace": pace, "temperature": temperature, "file": None,
                       "first_ms": None, "total_ms": None, "inr": 0.0, "error": ""}
                t0 = time.perf_counter()
                audio = bytearray()
                try:
                    with http.stream("POST", "/text-to-speech/stream", json=body) as res:
                        if res.status_code != 200:
                            row["error"] = f"HTTP {res.status_code}: {res.read()[:160].decode('utf-8', 'replace')}"
                        else:
                            for chunk in res.iter_bytes():
                                if row["first_ms"] is None:
                                    row["first_ms"] = round((time.perf_counter() - t0) * 1000)
                                audio.extend(chunk)
                except httpx.HTTPError as exc:
                    row["error"] = type(exc).__name__
                if audio and not row["error"]:
                    (out / name).write_bytes(bytes(audio))
                    row["file"] = f"voice-bakeoff/{name}"
                    row["total_ms"] = round((time.perf_counter() - t0) * 1000)
                    meter.record_tts(len(text))
                    # the meter prices v4-flash; v3 costs more, so keep our own figure here
                    row["inr"] = cost(model, len(text))
                    spent += row["inr"]
                rows.append(row)
                print(f"{speaker:24} {line_id:5} {row['first_ms'] or '-':>5} ms  {row['error'] or 'ok'}")
    write_page(ROOT / "docs" / "voice-bakeoff.html", rows, spent)
    print(f"wrote docs/voice-bakeoff.html, estimated spend {spent:.2f} rupees")
    return 0


def write_page(path: Path, rows: list[dict], spent: float) -> None:
    e = html.escape
    parts = ["<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>",
             "<title>Kalvi Thunai voice bake-off</title><style>",
             "body{font-family:system-ui,'Noto Sans Tamil',sans-serif;background:#f7fbf2;color:#1a1c19;margin:0 auto;padding:24px;max-width:900px}",
             "section{background:#fff;border:1px solid #c2c9bd;border-radius:20px;padding:16px 20px;margin:14px 0}",
             "h2{margin:0 0 2px;font-size:20px}small{color:#42493f}p{margin:10px 0 4px;font-size:18px}audio{width:100%}",
             ".bad{color:#ba1a1a}</style><h1>Which voice should Thunai have?</h1>",
             f"<p>Listen and pick one or two. Estimated spend for this page: {spent:.2f} rupees. ",
             "First sound is the time until the first audio arrives from this laptop.</p>"]
    seen = []
    for row in rows:
        key = (row["speaker"], row["model"], row["note"])
        if key not in seen:
            seen.append(key)
    for letter, key in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", seen):
        speaker, model, note = key
        parts.append(f"<section><h2>{letter}. {e(speaker)}</h2><small>{e(model)} · {e(note)}</small>")
        for row in [r for r in rows if (r["speaker"], r["model"], r["note"]) == key]:
            extra = f" · pace {row['pace']}" + (f" · temperature {row['temperature']}" if row["temperature"] else "")
            parts.append(f"<p>{e(row['text'])}</p>")
            if row["file"]:
                parts.append(f"<audio controls preload='none' src='{e(row['file'])}'></audio><small>{e(row['label'])} · "
                             f"{e(row['language'])}{e(extra)} · first sound {row['first_ms']} ms · {row['inr']:.2f} rupees</small>")
            else:
                parts.append(f"<small class='bad'>Not available: {e(row['error'])}</small>")
        parts.append("</section>")
    path.write_text("".join(parts), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
