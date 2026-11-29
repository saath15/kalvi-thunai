"""Measure the voice command router on 20 typed utterances: Sarvam (reasoning off) vs Gemini flash.

Spends real credit (a fraction of a rupee of Sarvam), so it only runs with KT_LIVE=1:

    KT_LIVE=1 python scripts/router_latency.py [--rounds 1] [--only sarvam|gemini]

Each call goes straight to the provider (no disk cache), is logged to the usage meter in the
main checkout's logs/usage.jsonl, and is scored by app.voice.router.interpret exactly as the
app would score it. Prints p50/p95 latency and accuracy per provider. Key values are read from
.env and never printed. Transcripts here are utterances written as a student would say them.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

CTX = {
    "screen": "learn",
    "profile": {"name": "Kavya", "class": 8, "medium": "tamil", "talk_language": "tanglish"},
    "topics": [{"id": "photosynthesis", "title_en": "Photosynthesis", "title_ta": "ஒளிச்சேர்க்கை"},
               {"id": "light-reflection", "title_en": "Reflection of light",
                "title_ta": "ஒளி எதிரொளிப்பு"},
               {"id": "microorganisms", "title_en": "Microorganisms",
                "title_ta": "நுண்ணுயிரிகள்"}],
    "profile_names": ["Arun"],
}

# (utterance, expected action, expected args subset)
CASES = [
    ("progress kaattu", "navigate", {"screen": "progress"}),
    ("settings thira", "navigate", {"screen": "settings"}),
    ("open my library", "navigate", {"screen": "library"}),
    ("photosynthesis padikkalam", "start_lesson", {"topic_id": "photosynthesis"}),
    ("ஒளி எதிரொளிப்பு பாடம் சொல்லிக் கொடு", "start_lesson", {"topic_id": "light-reflection"}),
    ("oru doubt, chedi yen pachaiya irukku", "ask_doubt", {}),
    ("why do we see our face in a mirror", "ask_doubt", {}),
    ("revise pannalam", "revise", {}),
    ("chapter 3 revise pannanum", "revise", {}),
    ("intha vaaram report kaattu", "show_report", {"period": "week"}),
    ("இந்த மாசம் நான் எப்படி படிச்சேன்னு காட்டு", "show_report", {"period": "month"}),
    ("switch to Arun", "switch_profile", {"name": "Arun"}),
    ("logout pannu", "switch_profile", {}),
    ("en class-a ninth-ku maathu", "change_setting", {"field": "class", "value": 9}),
    ("english-la pesu", "change_setting", {"field": "talk_language", "value": "english"}),
    ("innoru thadava sollu", "repeat", {}),
    ("konjam mella pesu", "slower", {}),
    ("stop pannu", "stop", {}),
    ("enna ellam solla mudiyum?", "help", {}),
    ("puriyala, innum easy-a sollu", "not_understood", {}),
    ("en password kavya123 ku maathu", "none", {"refused": "secret"}),
]


def _main_checkout() -> Path:
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                cwd=ROOT, capture_output=True, text=True, timeout=10,
                                check=True).stdout.strip()
        return Path(common).parent
    except (OSError, subprocess.SubprocessError):
        return ROOT


def _keys() -> dict:
    from dotenv import dotenv_values
    env = _main_checkout() / ".env"
    vals = dotenv_values(env) if env.exists() else {}
    return {k: (os.environ.get(k) or vals.get(k) or "").strip()
            for k in ("SARVAM_API_KEY", "GEMINI_API_KEY")}


def call_sarvam(messages, key):
    from app.book import llm
    body = {"model": llm.SARVAM_MODEL, "messages": messages, "max_tokens": 160,
            "temperature": 0.0, "stream": False, "response_format": {"type": "json_object"},
            "reasoning_effort": None}
    t0 = time.perf_counter()
    res = httpx.post(f"{llm.SARVAM_BASE}/v1/chat/completions", json=body, timeout=30,
                     headers={"api-subscription-key": key})
    dt = time.perf_counter() - t0
    if res.status_code != 200:
        raise RuntimeError(f"sarvam HTTP {res.status_code}: {res.text[:200]}")
    data = res.json()
    u = data.get("usage") or {}
    return data["choices"][0]["message"].get("content") or "", dt, \
        int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)


def call_gemini(messages, key):
    model = os.environ.get("KT_ROUTER_GEMINI_MODEL") or "gemini-3.7-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": m["content"]}]}
                     for m in messages if m["role"] != "system"],
        "generationConfig": {"maxOutputTokens": 1024, "temperature": 0.0,
                             "responseMimeType": "application/json",
                             "thinkingConfig": {"thinkingLevel":
                                                os.environ.get("KT_GEMINI_THINKING", "low")}},
    }
    for _ in range(4):
        t0 = time.perf_counter()
        res = httpx.post(url, json=payload, timeout=30, headers={"x-goog-api-key": key})
        dt = time.perf_counter() - t0
        if res.status_code == 429:
            time.sleep(15)
            continue
        break
    if res.status_code != 200:
        raise RuntimeError(f"gemini HTTP {res.status_code}: {res.text[:200]}")
    data = res.json()
    um = data.get("usageMetadata") or {}
    text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    return text, dt, int(um.get("promptTokenCount") or 0), int(um.get("candidatesTokenCount") or 0)


def correct(cmd, action, want) -> bool:
    if cmd.action != action:
        return False
    for k, v in want.items():
        got = cmd.refused if k == "refused" else cmd.args.get(k)
        if isinstance(v, str) and isinstance(got, str):
            if v.lower() != got.lower():
                return False
        elif got != v:
            return False
    return True


def pct(values, q):
    values = sorted(values)
    if not values:
        return float("nan")
    i = min(len(values) - 1, max(0, round(q * (len(values) - 1))))
    return values[i]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--only", choices=["sarvam", "gemini"])
    args = ap.parse_args()
    if os.environ.get("KT_LIVE") != "1":
        print("This spends credit. Run with KT_LIVE=1.")
        return 2
    from app import usage
    from app.book.llm import parse_json
    from app.voice import router as R

    meter = usage.UsageMeter(_main_checkout() / "logs", usage.DEFAULT_BUDGET_INR, persist=True)
    if meter.over_budget:
        print("Sarvam soft cap reached: not measuring.")
        return 3
    keys = _keys()
    before = meter.used_inr
    providers = [p for p in ("sarvam", "gemini") if not args.only or p == args.only]
    report = {}
    for provider in providers:
        key = keys["SARVAM_API_KEY" if provider == "sarvam" else "GEMINI_API_KEY"]
        if not key:
            print(f"{provider}: no key, skipped")
            continue
        fn = call_sarvam if provider == "sarvam" else call_gemini
        lat, ok, misses, errors = [], 0, [], 0
        for _ in range(args.rounds):
            for text, action, want in CASES:
                msgs = R.messages_for(text, CTX)
                try:
                    reply, dt, tin, tout = fn(msgs, key)
                except (RuntimeError, httpx.HTTPError, KeyError, IndexError) as exc:
                    errors += 1
                    misses.append((text, f"error {str(exc)[:80]}"))
                    continue
                meter.record_llm(tin, tout, provider=provider,
                                 model="router-latency")
                lat.append(dt)
                try:
                    cmd = R.interpret(reply, CTX, parse_json)
                except Exception:  # noqa: BLE001
                    cmd = R.Command()
                if correct(cmd, action, want):
                    ok += 1
                else:
                    misses.append((text, f"{cmd.action} {json.dumps(cmd.args, ensure_ascii=False)}"))
                if provider == "gemini":
                    time.sleep(4)  # free-tier rate limit
        n = len(CASES) * args.rounds
        report[provider] = {"p50_s": round(pct(lat, 0.5), 3), "p95_s": round(pct(lat, 0.95), 3),
                            "mean_s": round(statistics.mean(lat), 3) if lat else None,
                            "accuracy": f"{ok}/{n}", "errors": errors, "misses": misses}
    report["sarvam_spend_inr"] = round(meter.used_inr - before, 4)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
