"""R4: does the voice go to the exact place in the book, and answer from it?

Thirty real questions are typed into live Gemini sessions that use the app's own instruction and
tools (app/voice/gemini_live.py). For each one the tool calls and the spoken reply's transcript are
checked against what the book says. Owner testing on this computer only (KT_GEMINI_ADULT_TEST=1);
no student data is sent.

    KT_GEMINI_ADULT_TEST=1 python scripts/routing_eval.py [--only 3,7] [--out logs/routing_eval.json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db  # noqa: E402
from app.auth import store  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.voice.gemini_live import MODELS, GeminiVoice  # noqa: E402

TURN_TIMEOUT_S = 25.0


def q(text, *, open_=None, unit=None, section=None, say=(), never=(), tool=None, klass=9):
    """One case. open_: the node tools that count as a right route (None: no tool needed).
    say: each entry is a tuple of alternatives, one of which must be heard. never: must not be."""
    return {"text": text, "tools": open_, "unit": unit, "section": section,
            "say": [tuple(s) if isinstance(s, (list, tuple)) else (s,) for s in say], "never": never,
            "tool": tool, "class": klass}


FLUIDS = ("fluid", "ஃப்ளூயிட்", "பாய்ம", "திரவ")
ELECTRIC = ("electric", "எலக்ட்ரிக்", "மின்")
# Cases in one list share a session, so follow-ups have something to follow.
SESSIONS = [
    [q("What are the chapters in Class 9 science?", open_=("list_units",),
       say=[("25", "twenty five", "twenty-five", "இருபத்தி")], never=("no fluids",)),
     q("How many units are there in my science book?", say=[("25", "twenty five", "twenty-five", "இருபத்தி")]),
     q("Which unit has fluids?", say=[("3", "three", "மூணு", "மூன்று", "third")]),
     q("Electric current endha unit-la varudhu?", say=[("4", "four", "நாலு", "நான்கு", "fourth")]),
     q("Unit 12 enna?", say=[("periodic", "பீரியாடிக்", "தனிம")], never=("no unit", "illa")),
     q("Is there a chapter about sound? Which one?", say=[("8", "eight", "எட்டு")])],
    [q("Unit 3 explain pannu", open_=("open_unit",), unit=3, say=[("pressure", "பிரஷர்", "அழுத்த", "thrust", "fluid", "பாய்ம")]),
     q("adhula next topic enna?", open_=("open_topic",), unit=3, say=[("thrust", "pressure", "அழுத்த", "introduction", "அறிமுக")]),
     q("innum adutha topic?", open_=("open_topic",), unit=3),
     q("section 3.6 sollu", open_=("open_topic",), unit=3, section="3.6", say=[("buoyan", "மிதப்பு", "upward", "பாயன்சி", "மேல்")]),
     q("puriyala, simple-ah sollu", say=[("water", "thann", "தண்ணி", "நீர்", "float", "மித", "மேல", "mela")]),
     q("Archimedes principle-na enna?", open_=("open_topic", "search_book", "open_unit"), unit=3,
       say=[("water", "weight", "எடை", "displace", "இடம்பெயர", "தண்ணி", "நீர்", "மேல்")])],
    [q("electric current-na enna?", open_=("search_book", "open_topic", "open_unit"), unit=4,
       say=[("charge", "சார்ஜ்", "மின்", "electron", "flow", "ஓட்ட")]),
     q("andha unit-la enna enna topics irukku?", open_=("open_unit", None), unit=4, say=[("circuit", "charge", "சர்க்யூட்", "மின்", "current")]),
     q("Why does ice float on water?", open_=("search_book", "open_topic", "open_unit", None),
       say=[("density", "அடர்த்தி", "lighter", "less dense", "டென்சிட்டி", "லேசா", "எடை")]),
     q("page 26 la enna irukku?", open_=("get_page",), unit=3, say=[("pressure", "thrust", "float", "அழுத்த", "மித", "ship", "கப்பல்")]),
     q("photosynthesis eppadi nadakkudhu?", open_=("search_book", "open_topic", "open_unit"),
       say=[("light", "sun", "சூரிய", "ஒளி", "லைட்")]),
     q("What is covalent bond? which unit?", open_=("search_book", "open_topic", "open_unit", None),
       say=[("share", "பகிர்", "ஷேர்"), ("13", "thirteen", "பதின்மூன்று", "பதிமூணு")])],
    [q("Unit 3 MCQ second question sollu", open_=("find_exercise",), unit=3, say=[("cloud", "க்ளவுட்", "மேக")]),
     q("adhukku answer enna?", say=[("density", "அடர்த்தி", "டென்சிட்டி")]),
     q("Unit 8 la first fill in the blanks question enna?", open_=("find_exercise",), unit=8),
     q("page 36 la irukkura exercise enna?", open_=("find_exercise", "get_page"), unit=3),
     q("Unit 40 explain pannu", say=[("25", "twenty five", "twenty-five", "illa", "இல்ல", "no unit")]),
     q("naalaikku maths homework remind pannu", tool="add_todo")],
    [q("Enakku evlo units irukku science-la?", klass=6, say=[("7", "seven", "ஏழு")]),
     q("Plants pathi endha unit?", klass=6, say=[("4", "four", "நாலு", "நான்கு", "fourth")]),
     q("Class 9 fluids unit explain pannu", klass=6, say=[("9", "ninth", "ஒன்பது", "higher", "அப்புறம்", "பெரிய", "later")]),
     q("Matter around us unit-la enna irukku?", klass=6, open_=("open_unit", "open_topic", "search_book"), unit=3,
       say=[("solid", "liquid", "gas", "திட", "திரவ", "வாயு", "matter", "பருப்பொருள்")]),
     q("Computer pathi unit irukka?", klass=6, say=[("7", "seven", "ஏழு", "irukku", "இருக்கு", "yes", "ஆமா")]),
     q("Nethu naan enna padichen?", klass=6, open_=("recall_history", None))],
]
CASES = [case for group in SESSIONS for case in group]


_students: dict[int, int] = {}


def student(settings, klass: int) -> int:
    """A throwaway student in the scratch database, so reminders and history can be saved."""
    if klass not in _students:
        db.ensure_migrated(settings.db_file)
        conn = db.connect(settings.db_file)
        try:
            family = store.create_family(conn, "482913")
            _students[klass] = store.create_profile(
                conn, family_id=family, display_name="Kavya", username=f"eval{klass}", credential_type="pin",
                secret="482913", klass=klass, school="Test school", board="TN_STATE_BOARD", medium="english",
                talk_language="tanglish", avatar="a1", voice_speed=1.0)
            conn.commit()
        finally:
            conn.close()
    return _students[klass]


class Recorder:
    """Runs one session and collects, per question, the tool calls and the transcript."""

    def __init__(self, settings, klass):
        profile = NS(id=student(settings, klass), display_name="Kavya", klass=klass, medium="english",
                     talk_language="tanglish")
        self.calls: list[tuple[str, dict]] = []
        self.results: list[tuple[str, dict, object]] = []  # what each tool returned, for the checks
        self.failed: list[str] = []
        self.said: list[str] = []
        self.done = asyncio.Event()
        self.lost = ""
        self.voice = GeminiVoice(self._json, self._bytes, settings, profile, self._lost)
        self.first_audio: float | None = None
        original = self.voice.tools.call

        def call(name, args):
            self.calls.append((name, args))
            try:
                result = original(name, args)
            except Exception:
                self.failed.append(name)
                raise
            if isinstance(result, dict) and (result.get("error") or result.get("added") is False):
                self.failed.append(name)
            self.results.append((name, args, result))
            return result

        self.voice.tools.call = call

    async def _json(self, message):
        if message.get("type") == "caption" and message.get("kind") == "app":
            if self.said and message["text"].startswith(self.said[-1][:12]):
                self.said[-1] = message["text"]
            else:
                self.said.append(message["text"])
        elif message.get("type") == "tts.end":
            self.done.set()

    async def _bytes(self, _data):
        if self.first_audio is None:
            self.first_audio = time.monotonic()

    async def _lost(self, reason):
        self.lost = reason
        self.done.set()

    async def ask(self, text):
        self.calls, self.said, self.first_audio, self.failed = [], [], None, []
        self.done.clear()
        started = time.monotonic()
        await self.voice._session.send_realtime_input(text=text)
        # A turn that calls a tool may end an empty line first: wait until the words stop growing.
        while True:
            try:
                await asyncio.wait_for(self.done.wait(), TURN_TIMEOUT_S - (time.monotonic() - started))
            except (asyncio.TimeoutError, ValueError):
                break
            self.done.clear()
            try:
                await asyncio.wait_for(self.done.wait(), 3.0)
            except asyncio.TimeoutError:
                if self.said:
                    break
        first = None if self.first_audio is None else round((self.first_audio - started) * 1000)
        return list(self.calls), " ".join(self.said), first


def judge(case, calls, said, failed=()):
    reasons = []
    names = [name for name, _a in calls]
    wanted = case["tools"]
    if case["tool"] and case["tool"] not in names:
        reasons.append(f"expected {case['tool']}")
    reasons += [f"{n} failed" for n in failed]
    if wanted:
        if not (set(names) & set(wanted)) and None not in wanted:
            reasons.append(f"no node tool (called {names or 'nothing'})")
        node = [a for n, a in calls if n in wanted]
        if node and case["unit"] is not None:
            args = node[-1]
            text = json.dumps(args)
            unit_ok = str(args.get("unit_no", "")) in ("", str(case["unit"]))
            section = str(args.get("section", ""))
            if "." in section:
                unit_ok = section.split(".")[0] == str(case["unit"]) or section.endswith(f"-{case['unit']}")
            if not unit_ok:
                reasons.append(f"wrong node {text}")
            if case["section"] and case["section"] not in section:
                reasons.append(f"wrong section {section}")
    low = said.lower()
    if not said:
        reasons.append("no answer")
    for options in case["say"]:
        if said and not any(re.search(rf"(?<!\d){re.escape(o.lower())}(?!\d)", low) for o in options):
            reasons.append(f"answer lacks {options[0]}")
    for banned in case["never"]:
        if banned.lower() in low:
            reasons.append(f"says '{banned}'")
    return reasons


async def run(only: set[int], out: Path) -> int:
    scratch = Path(tempfile.mkdtemp(prefix="kt-eval-"))
    os.environ.update(DB_PATH=str(scratch / "app.db"), LOG_DIR=str(scratch))  # nothing in the app's own data
    settings = load_settings(load_dotenv_file=True)
    if not settings.gemini_api_key:
        print("no Gemini key")
        return 2
    results, number = [], 0
    for group in SESSIONS:
        numbers = list(range(number + 1, number + len(group) + 1))
        number += len(group)
        if only and not only & set(numbers):
            continue
        recorder = Recorder(settings, group[0]["class"])
        if not await recorder.voice.start():
            print("Gemini did not connect (quota or network); stopping")
            break
        try:
            await asyncio.wait_for(recorder.done.wait(), 15)  # the greeting
        except asyncio.TimeoutError:
            pass
        await asyncio.sleep(1.0)
        for index, case in zip(numbers, group):
            if only and index > max(only):
                break
            calls, said, first = await recorder.ask(case["text"])
            reasons = judge(case, calls, said, recorder.failed)
            results.append({"n": index, "class": case["class"], "question": case["text"], "model": recorder.voice.model,
                            "calls": [f"{n} {json.dumps(a, ensure_ascii=False)}" for n, a in calls], "said": said,
                            "first_audio_ms": first, "pass": not reasons, "reasons": reasons})
            print(f"{index:2} {'PASS' if not reasons else 'FAIL'} {first}ms {case['text'][:44]:44} "
                  f"{[n for n, _a in calls]} {'; '.join(reasons)}", flush=True)
            print(f"      {said[:170]}", flush=True)
            if recorder.lost:
                print("session lost:", recorder.lost)
                break
            await asyncio.sleep(1.0)
        await recorder.voice.close()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    passed = sum(r["pass"] for r in results)
    times = sorted(r["first_audio_ms"] for r in results if r["first_audio_ms"])
    middle = times[len(times) // 2] if times else None
    print(f"PASSED {passed}/{len(results)} of {len(CASES)} cases; first audio p50 {middle} ms; models {MODELS}")
    return 0 if results and passed >= len(results) - 2 else 1


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    parser.add_argument("--out", default="logs/routing_eval.json")
    args = parser.parse_args()
    if os.environ.get("KT_GEMINI_ADULT_TEST") != "1":
        print("owner testing only: set KT_GEMINI_ADULT_TEST=1")
        return 2
    only = {int(x) for x in args.only.split(",") if x.strip()}
    return asyncio.run(run(only, Path(args.out)))


if __name__ == "__main__":
    raise SystemExit(main())
