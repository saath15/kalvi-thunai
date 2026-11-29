"""Drive one full lesson over the WebSocket like the browser does, with recorded audio.

    KT_LIVE=1 python scripts/ws_lesson_demo.py --serve            start a local server and run
    KT_LIVE=1 python scripts/ws_lesson_demo.py --url ws://127.0.0.1:8000/ws

The script plays the student: for each `lesson.listen` turn it streams 16 kHz PCM in 100 ms
frames in real time with VAD edges, exactly as the browser would:
    topic, teach, probe   tests/audio/tanglish.wav (then silence)
    confirm               a short "aama" clip (rendered once with Sarvam TTS, cached)
    story_tail, others    silence (so the timers run)
Everything the server sends is printed as one line per event (lesson events, app captions,
final captions, errors). It stops at `lesson.done` or after --max-s seconds. Live: it spends
Sarvam credit (STT seconds, TTS of uncached lines, LLM calls), a few rupees at most; the spend
is metered by the server into logs/usage.jsonl.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.voice.audio import read_wav, silence  # noqa: E402

FRAME = 3200  # 100 ms of 16 kHz mono 16-bit
CLIP = ROOT / "tests" / "audio" / "tanglish.wav"
YES_CLIP = ROOT / "data" / "cache" / "demo" / "aama.wav"
YES_TEXT = "ஆமா, சரி."


def main_checkout() -> Path:
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        return Path(common).parent
    except (OSError, subprocess.SubprocessError):
        return ROOT


def env_with_keys() -> dict:
    """The server's environment: the main checkout's .env values (never printed)."""
    env = os.environ.copy()
    path = main_checkout() / ".env"
    if path.exists():
        from dotenv import dotenv_values

        for k, v in dotenv_values(path).items():
            if v and k not in env:
                env[k] = v
    return env


def yes_clip(env: dict) -> bytes:
    if not YES_CLIP.exists():
        from app.voice.audio import pcm_to_wav
        from app.voice.tts import SarvamTTS

        key = env.get("SARVAM_API_KEY")
        if not key:
            return b""
        tts = SarvamTTS(key, cache_dir=YES_CLIP.parent, sample_rate=16000)
        pcm = asyncio.run(tts.synth(YES_TEXT))
        YES_CLIP.parent.mkdir(parents=True, exist_ok=True)
        YES_CLIP.write_bytes(pcm_to_wav(pcm, 16000))
    pcm, _ = read_wav(YES_CLIP)
    return pcm


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(env: dict) -> tuple[subprocess.Popen, str]:
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1",
         "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env=env)
    import httpx

    for _ in range(120):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200:
                return proc, f"ws://127.0.0.1:{port}/ws"
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    proc.kill()
    raise SystemExit("server did not start")


def short(ev: dict) -> str:
    t = ev.get("type")
    if t == "caption":
        return f"caption.{ev.get('kind')}: {ev.get('text', '')[:90]}"
    keep = {k: v for k, v in ev.items() if k != "type"}
    text = json.dumps(keep, ensure_ascii=False)
    return f"{t}: {text[:160]}"


async def run(url: str, args, yes_pcm: bytes) -> int:
    import websockets

    clip, rate = read_wav(CLIP)
    assert rate == 16000, "tests/audio/tanglish.wav must be 16 kHz"
    t0 = time.monotonic()
    stats = {"listen": [], "events": 0}
    async with websockets.connect(url, max_size=None) as ws:
        hello = json.loads(await ws.recv())
        print(f"hello: keys {hello.get('keys')}, voice {hello.get('voice')}")
        await ws.send(json.dumps({"type": "lesson.start", **({"request": args.request} if args.request else {}),
                                  "profile": {"display_name": args.name, "class": 8,
                                              "medium": args.medium, "talk_language": "tanglish"}}))
        speaking = asyncio.Lock()

        async def stream(pcm: bytes, tail_ms: int) -> None:
            async with speaking:
                await asyncio.sleep(0.6)
                if pcm:
                    await ws.send(json.dumps({"type": "vad", "event": "speech_start"}))
                    for i in range(0, len(pcm), FRAME):
                        await ws.send(pcm[i:i + FRAME])
                        await asyncio.sleep(0.1)
                    await ws.send(json.dumps({"type": "vad", "event": "speech_end"}))
                quiet = silence(tail_ms)
                for i in range(0, len(quiet), FRAME):
                    await ws.send(quiet[i:i + FRAME])
                    await asyncio.sleep(0.1)

        task = None
        while time.monotonic() - t0 < args.max_s:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=args.max_s)
            except asyncio.TimeoutError:
                break
            if isinstance(msg, bytes):
                continue
            ev = json.loads(msg)
            stats["events"] += 1
            t = ev.get("type", "")
            if t.startswith("lesson.") or t == "error" or (t == "caption" and ev.get("kind") != "partial"):
                print(f"{time.monotonic() - t0:6.1f}s  {short(ev)}")
            if t == "lesson.listen":
                kind = ev.get("kind")
                stats["listen"].append(kind)
                if task and not task.done():
                    task.cancel()
                # Only speech and a short tail are streamed (STT bills audio seconds); the
                # server's own timers run the silences.
                if kind in ("topic", "teach") or (kind == "probe" and args.answer_probes):
                    task = asyncio.create_task(stream(clip, 1500))
                elif kind in ("confirm",):
                    if yes_pcm:
                        task = asyncio.create_task(stream(yes_pcm, 1500))
                    else:
                        await ws.send(json.dumps({"type": "lesson.confirm", "yes": True}))
            elif t == "lesson.topic_cards" and ev.get("cards"):
                await ws.send(json.dumps({"type": "lesson.pick", "topic_id": ev["cards"][0]["id"]}))
            elif t == "lesson.distress":
                await ws.send(json.dumps({"type": "lesson.resume"}))
            elif t == "lesson.stt_down":
                print("STT down: stopping the demo")
                await ws.send(json.dumps({"type": "lesson.stop"}))
            elif t == "lesson.done":
                print(f"done in {time.monotonic() - t0:.0f} s: {ev}")
                print(f"listen turns: {stats['listen']}")
                return 0 if ev.get("saved") or ev.get("stopped") is None else 1
        await ws.send(json.dumps({"type": "lesson.stop"}))
    print("no lesson.done within the time limit")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    ap.add_argument("--serve", action="store_true", help="start a local server for the run")
    ap.add_argument("--request", default="", help="topic words to skip the spoken topic turn")
    ap.add_argument("--name", default="Kavya")
    ap.add_argument("--medium", default="tamil")
    ap.add_argument("--answer-probes", action="store_true", help="answer probes with the clip too")
    ap.add_argument("--max-s", type=float, default=420.0)
    args = ap.parse_args()
    if os.environ.get("KT_LIVE") != "1":
        print("live: set KT_LIVE=1 (spends Sarvam credit)")
        return 2
    env = env_with_keys()
    env.setdefault("LOG_DIR", str(ROOT / "logs" / "demo"))  # this run's own meter log
    yes_pcm = yes_clip(env)
    proc = None
    url = args.url
    if args.serve or not url:
        proc, url = start_server(env)
    try:
        return asyncio.run(run(url, args, yes_pcm))
    finally:
        if proc is not None:
            proc.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
