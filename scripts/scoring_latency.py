"""Scoring latency and agreement on the real scoring prompt and a real Class 8 pack.

    KT_LIVE=1 python scripts/scoring_latency.py [--topic c8-19.6] [--rounds 2] [--models ...]

1. Transcripts (cached in data/cache/brain_scoring/): real key-idea sentences of the topic (and
   of one other topic, for off-topic answers) are rendered with Sarvam TTS at 16 kHz, then
   transcribed by the live Sarvam STT, one clip per sentence. Ten explanations are assembled from
   those transcripts: full, mixed Tamil and English, half, one idea, nothing, off-topic.
   Each one carries the ideas it should cover (the sentences it was built from).
2. Each model scores every transcript with the lesson's real scoring prompt
   (app/brain/understand.py), uncached, `rounds` times: time to the complete JSON reply.
3. Report p50/p95 per model, the per-idea status agreement between models, and accuracy
   against the construction labels (an idea is "covered" when its sentence is in the transcript;
   "partly" counts as half).

Spend goes through the usage meter of the MAIN checkout (logs/usage.jsonl); the script prints
the rupees this run added. It refuses to run without KT_LIVE=1 and stops before a call that
would take the run past --max-inr.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main_checkout() -> Path:
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        return Path(common).parent
    except (OSError, subprocess.SubprocessError):
        return ROOT


MAIN = main_checkout()
os.environ.setdefault("KT_DOTENV", str(MAIN / ".env"))

from app import usage  # noqa: E402
from app.book import llm  # noqa: E402
from app.book.keys import get_key  # noqa: E402
from app.book.store import BookStore  # noqa: E402
from app.brain.content import Library  # noqa: E402
from app.brain.understand import Understand  # noqa: E402

CACHE = ROOT / "data" / "cache" / "brain_scoring"
DONT_KNOW = "எனக்கு தெரியல."  # a student saying "I don't know" (not lesson content)


def meter() -> usage.UsageMeter:
    return usage.configure(MAIN / "logs", usage.DEFAULT_BUDGET_INR)


# ---- 1. transcripts ----------------------------------------------------------------------------
async def tts_stt(key: str, text: str, keyterms: list[str], m: usage.UsageMeter) -> str:
    from app.voice.audio import silence
    from app.voice.stt import CHUNK_BYTES, RealtimeSTT
    from app.voice.tts import SarvamTTS

    tts = SarvamTTS(key, cache_dir=CACHE / "tts", sample_rate=16000, meter=m)
    pcm = await tts.synth(text, allow_latin=True)
    await tts.aclose()
    stt = RealtimeSTT(key, keyterms=keyterms, meter=m, stream_type="fast",
                      extra_query={"silence_duration_ms": "400", "min_speech_duration_ms": "100"})
    await stt.start()

    async def drain():
        async for _ in stt.events():
            pass

    reader = asyncio.create_task(drain())
    audio = pcm + silence(1200)
    for i in range(0, len(audio), CHUNK_BYTES):
        await stt.send_audio(audio[i:i + CHUNK_BYTES])
        await asyncio.sleep(0.1)  # real time
    for _ in range(40):
        if stt.finals:
            break
        await asyncio.sleep(0.1)
    await stt.close()
    try:
        await asyncio.wait_for(reader, 5)
    except asyncio.TimeoutError:
        reader.cancel()
    return stt.transcript


def build_clips(lib: Library, topic_id: str, other_id: str, m: usage.UsageMeter, max_inr: float,
                start_inr: float) -> dict:
    path = CACHE / f"clips-{topic_id}.json"
    clips = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    topic, other = lib.topic(topic_id), lib.topic(other_id)
    wanted = {f"en:{i.id}": (i.en, topic) for i in topic.ideas}
    wanted[f"ta:{topic.ideas[0].id}"] = (topic.ideas[0].ta, topic)
    wanted[f"en:{other.ideas[0].id}"] = (other.ideas[0].en, other)
    wanted["dont_know"] = (DONT_KNOW, topic)
    key = get_key("SARVAM_API_KEY")
    for cid, (text, t) in wanted.items():
        if cid in clips:
            continue
        if not key:
            raise SystemExit("SARVAM_API_KEY not set: cannot make transcripts")
        if m.used_inr - start_inr > max_inr:
            raise SystemExit(f"stopping: this run passed {max_inr} rupees")
        heard = asyncio.run(tts_stt(key, text, t.keyterms(), m))
        clips[cid] = {"text": text, "heard": heard}
        print(f"  clip {cid}: {len(text)} chars -> {len(heard.split())} words heard")
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(clips, ensure_ascii=False, indent=1), encoding="utf-8")
    return clips


def explanations(topic, other, clips: dict) -> list[dict]:
    ids = topic.idea_ids
    en = lambda i: clips[f"en:{ids[i]}"]["heard"]  # noqa: E731
    sets = [
        ("full", [en(k) for k in range(len(ids))], ids),
        ("full_mixed", [clips[f"ta:{ids[0]}"]["heard"]] + [en(k) for k in range(1, len(ids))], ids),
        ("half_first", [en(k) for k in range(3)], ids[:3]),
        ("half_last", [en(k) for k in range(3, len(ids))], ids[3:]),
        ("one", [en(1)], ids[1:2]),
        ("one_tamil", [clips[f"ta:{ids[0]}"]["heard"]], ids[:1]),
        ("nothing", [clips["dont_know"]["heard"]], []),
        ("off_topic", [clips[f"en:{other.ideas[0].id}"]["heard"]], []),
        ("off_topic_plus_one", [clips[f"en:{other.ideas[0].id}"]["heard"], en(4)], ids[4:5]),
        ("two_scattered", [en(1), en(len(ids) - 1)], [ids[1], ids[-1]]),
    ]
    return [{"name": n, "transcript": " ".join(p for p in parts if p), "expect": e} for n, parts, e in sets]


# ---- 2. timing ---------------------------------------------------------------------------------
def timed_complete(model: str, times: list[float]):
    def complete(messages, **kw):
        t0 = time.perf_counter()
        res = llm.complete(messages, use_cache=False, model=model, **kw)
        times.append(time.perf_counter() - t0)
        return res
    return complete


def pct(values: list[float], q: float) -> float:
    v = sorted(values)
    if not v:
        return float("nan")
    k = (len(v) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def accuracy(statuses: dict, expect: list[str], ids: list[str]) -> float:
    score = 0.0
    for i in ids:
        s = statuses.get(i, "missing")
        want = "covered" if i in expect else "missing"
        score += 1.0 if s == want else (0.5 if s == "partly" else 0.0)
    return score / len(ids)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default="c8-19.6")
    ap.add_argument("--other", default="c8-14.4")
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--models", default="sarvam:sarvam-105b,sarvam:sarvam-105b-conversations,gemini")
    ap.add_argument("--max-inr", type=float, default=6.0)
    args = ap.parse_args()
    if os.environ.get("KT_LIVE") != "1":
        print("live: set KT_LIVE=1 (spends Sarvam credit)")
        return 2
    m = meter()
    start_inr = m.used_inr
    lib = Library(BookStore(ROOT / "data"), index_getter=lambda: None)
    topic, other = lib.topic(args.topic), lib.topic(args.other)
    print(f"topic {topic.id} ({topic.title_en}), {len(topic.ideas)} ideas, page {topic.page}")
    clips = build_clips(lib, args.topic, args.other, m, args.max_inr, start_inr)
    tests = explanations(topic, other, clips)
    results: dict = {}
    for model in [x.strip() for x in args.models.split(",") if x.strip()]:
        times: list[float] = []
        u = Understand(timed_complete(model, times), timeout=30)
        per = []
        ok = True
        for r in range(args.rounds):
            for t in tests:
                if model.startswith("sarvam") and m.used_inr - start_inr > args.max_inr:
                    print("stopping: spend cap for this run reached")
                    ok = False
                    break
                try:
                    res = u.score(topic, t["transcript"])
                except Exception as exc:  # quota or outage: report and go on
                    print(f"  {model}: {type(exc).__name__}: {str(exc)[:120]}")
                    ok = False
                    break
                if res.source != "llm":
                    print(f"  {model}: provider unavailable (fallback scoring); skipped")
                    ok = False
                    break
                if r == 0:
                    per.append({s.idea_id: s.status for s in res.ideas})
            if not ok:
                break
        if not per:
            results[model] = {"error": "no results"}
            continue
        results[model] = {
            "calls": len(times), "p50_s": round(pct(times, 0.5), 2), "p95_s": round(pct(times, 0.95), 2),
            "mean_s": round(statistics.mean(times), 2) if times else None,
            "accuracy": round(statistics.mean(accuracy(p, t["expect"], topic.idea_ids)
                                              for p, t in zip(per, tests)), 3),
            "statuses": per,
        }
        print(f"{model}: p50 {results[model]['p50_s']} s, p95 {results[model]['p95_s']} s, "
              f"accuracy {results[model]['accuracy']} over {len(per)} transcripts, {len(times)} calls")
    models = [k for k, v in results.items() if "statuses" in v]
    agree = {}
    for a in range(len(models)):
        for b in range(a + 1, len(models)):
            pa, pb = results[models[a]]["statuses"], results[models[b]]["statuses"]
            n = same = 0
            for x, y in zip(pa, pb):
                for iid in topic.idea_ids:
                    n += 1
                    same += x.get(iid) == y.get(iid)
            agree[f"{models[a]} vs {models[b]}"] = round(same / n, 3) if n else None
    for k, v in agree.items():
        print(f"agreement {k}: {v}")
    spent = m.used_inr - start_inr
    print(f"this run added {spent:.3f} rupees to the meter (main checkout logs/usage.jsonl)")
    out = {"topic": topic.id, "transcripts": tests, "results": results, "agreement": agree,
           "spent_inr": round(spent, 4), "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "latest.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
