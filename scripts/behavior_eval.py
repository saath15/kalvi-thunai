"""Live checks of three behaviours on the Gemini voice (owner testing on this computer only):
  language   the default reply is Tanglish in Latin letters (5 questions asked in different ways)
  end        a goodbye ends the session after one line; a topic switch does not (4 cases)
  screen     "this question" is answered from what is on the screen, without asking which one (2 cases)
  tb1        deep science questions answered from the book page that holds them (10 + 3 off-book)
  subjects   2 deep questions per subject (maths, social, english, tamil) for classes 9 and 10 (16)

    KT_GEMINI_ADULT_TEST=1 python scripts/behavior_eval.py [language|end|screen ...]
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import db  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.voice import screen as screen_mod  # noqa: E402
import routing_eval as base  # noqa: E402

TAMIL_WORDS = re.compile(r"\b(na|dhaan|than|irukku|irukkum|pannum|panni|pannunga|vechu|seri|sari|aama|enna|ippo|"
                         r"appo|nalla|paaru|paakalam|paakkalaam|solren|sollu|illa|ku|la|oda|um|ah|nu|dhan|"
                         r"romba|konjam|evlo|epdi|eppadi|idhu|adhu|ungaluku|unakku|naan|nee|neenga|thaane|thanoda|saappaada|panra|pathi|vachi|aana)\b", re.I)

LANGUAGE = ["Which state is Kharagpur in?", "photosynthesis na enna", "Explain pressure in simple words",
            "Is the sun a star?", "what is the unit of force"]
SCREEN = screen_mod.clean({
    "type": "screen", "route": "/app/exercises", "subject": "science", "unit_no": 1, "page": 11,
    "exercise": {"id": "c9-1-1-1", "part": "I Choose the correct answer", "q_no": 1,
                 "text": "Which is the correct order of length units?",
                 "options": ["a) mm < cm < m < km", "b) mm > cm > m > km", "c) km < m < cm < mm",
                             "d) mm > m > cm > km"], "selected": "b", "attempts": 1}})


# TB-1: questions deep inside units. Each needs the book text that was read to contain its key terms,
# the answer to use them, and two questions of one unit to read different pages.
DEEP = [
    ("why does a ship float but a needle sink?", ("buoyan", "densit"), 3),
    ("what is Archimedes principle, with an example", ("archimedes",), 3),
    ("what is Pascal's law", ("pascal",), 3),
    ("what is atmospheric pressure", ("atmospher",), 3),
    ("difference between mass and weight", ("mass", "weight"), 1),
    ("how does a vernier caliper zero error work?", ("zero error", "vernier"), 1),
    ("difference between speed and velocity", ("velocity", "speed"), 2),
    ("what is electric current", ("current", "charge"), 4),
    ("how does a magnet attract iron", ("magnet",), 5),
    ("how does sound travel through air", ("sound", "wave"), 8),
]
# TB-1 for the other subjects: (class, subject, question, terms the book text must carry).
SUBJECT_DEEP = [
    (9, "maths", "In my maths book, how do I factorise x^2 - 5x + 6?", ("factor",)),
    (9, "maths", "maths: what is set builder form?", ("set builder",)),
    (9, "social", "social science: what was the Sangam age?", ("sangam",)),
    (9, "social", "social science lesson: what are endogenetic processes?", ("endogenetic",)),
    (9, "english", "In my English book, who wrote Stopping by Woods on a Snowy Evening?", ("frost", "stopping by woods")),
    (9, "english", "English grammar: what is a preposition?", ("preposition",)),
    (9, "tamil", "தமிழ் பாடம்: திருக்குறள் என்றால் என்ன?", ("திருக்குறள்", "குறள்")),
    (9, "tamil", "தமிழ் பாடம்: திராவிட மொழிக்குடும்பம் பற்றி சொல்லுங்கள்", ("திராவிட",)),
    (10, "maths", "maths: what is the Euclid division lemma?", ("euclid", "division")),
    (10, "maths", "maths: what is an arithmetic progression?", ("arithmetic progression", "common difference")),
    (10, "social", "social science: what were the causes of the first world war?", ("world war",)),
    (10, "social", "social science civics: what is the preamble of the Indian constitution?", ("preamble",)),
    (10, "english", "English: what is a metaphor?", ("metaphor",)),
    (10, "english", "In my English book, what happens in His First Flight?", ("seagull", "flight")),
    (10, "tamil", "தமிழ் பாடம்: திருக்குறள் என்றால் என்ன?", ("திருக்குறள்", "குறள்")),
    (10, "tamil", "தமிழ் பாடம்: அன்னை மொழியே பாடல் எதைப் பற்றியது?", ("அன்னை", "மொழி")),
]
BOOK_TOOLS = ("search_book", "open_topic", "open_unit", "get_page", "list_units")
OFF_BOOK = ["how does a rocket work?", "what is a black hole?", "why is the sky blue?"]
REFUSALS = re.compile(r"(not in (your|the) book|don't know|do not know|theriyaadhu|theriyala|can't help|cannot help)", re.I)


def read_pages(results, terms=()) -> tuple[str, set]:
    """All the book text a lookup returned, and the pages whose own passage carries the terms."""
    text, pages = [], set()
    for name, _args, result in results:
        if not isinstance(result, dict):
            continue
        for item in result.get("passages", []) or []:
            text.append(str(item.get("text", "")))
            pages.add(item.get("page"))
        if name in ("open_topic", "open_unit", "get_page"):
            body = str(result.get("text", ""))
            text.append(body)
            marked = re.split(r"\[page (\d+)\]", body)  # ["", "26", "text", "27", "text", ...]
            hits = {int(marked[i]) for i in range(1, len(marked) - 1, 2)
                    if any(t in marked[i + 1].lower() for t in terms)}
            pages |= hits or {result.get("page")}
    return " ".join(text).lower(), {p for p in pages if p}


async def one_session(settings, klass, questions, screen=None, wait_end=False, keep=None):
    recorder = base.Recorder(settings, klass)
    if screen:
        recorder.voice.tools.screen = screen
    if not await recorder.voice.start():
        return None
    out = []
    try:
        try:
            await asyncio.wait_for(recorder.done.wait(), 15)  # the greeting
        except asyncio.TimeoutError:
            pass
        await asyncio.sleep(1.0)
        for text in questions:
            recorder.voice._heard = text  # typed here, so stand in for the speech transcript
            calls, said, first = await recorder.ask(text)
            if keep is not None:
                keep.append((text, list(recorder.results)))
            out.append((text, [n for n, _a in calls], said, first, recorder.voice.closed))
            await asyncio.sleep(1.0)
    finally:
        await recorder.voice.close()
    return out


def latin_tanglish(said: str) -> bool:
    return bool(said) and not re.search(r"[ऀ-෿぀-鿿]", said) and bool(TAMIL_WORDS.search(said))


def _main_checkout_env() -> None:
    """In a git worktree the keys stay in the main checkout's .env: read it in place (nothing is
    printed or copied), without overriding variables already set."""
    import subprocess

    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                cwd=Path(__file__).resolve().parent, capture_output=True, text=True,
                                timeout=10, check=True).stdout.strip()
        env_file = Path(common).parent / ".env"
        if env_file.exists() and not (Path(__file__).resolve().parent.parent / ".env").exists():
            from dotenv import load_dotenv

            load_dotenv(env_file, override=False)
    except (OSError, subprocess.SubprocessError, ImportError):
        pass


async def main(parts: set[str]) -> int:
    scratch = Path(tempfile.mkdtemp(prefix="kt-behave-"))
    os.environ.update(DB_PATH=str(scratch / "app.db"), LOG_DIR=str(scratch))
    _main_checkout_env()
    settings = load_settings(load_dotenv_file=True)
    if not settings.gemini_api_key:
        print("no Gemini key")
        return 2
    failures = 0
    if "language" in parts:
        got = await one_session(settings, 9, LANGUAGE)
        ok = 0
        for text, _calls, said, first, _closed in got or []:
            good = latin_tanglish(said)
            ok += good
            print(f"  language {'PASS' if good else 'FAIL'} {first}ms {text[:34]:34} {said[:110]}")
        print(f"LANGUAGE {ok}/{len(LANGUAGE)} default Tanglish in Latin letters")
        failures += ok < len(LANGUAGE)
    if "end" in parts:
        cases = [("bye Thunai, thanks a lot", True), ("thanks, that's all for today", True),
                 ("sari, apram paakkalaam", True), ("bye-bye to this topic, let us do the next one", False)]
        ok = 0
        for text, should_end in cases:
            got = await one_session(settings, 9, ["pressure na enna", text])
            if not got:
                print("  end: no connection")
                continue
            _t, calls, said, _f, closed = got[-1]
            ended = "end_session" in calls
            good = ended == should_end and closed == should_end and bool(said)
            ok += good
            print(f"  end {'PASS' if good else 'FAIL'} want_end={should_end} ended={ended} closed={closed} {text[:30]:30} {said[:90]}")
        print(f"END {ok}/{len(cases)}")
        failures += ok < len(cases)
    if "screen" in parts:
        cases = ["indha question-ku answer enna?", "ippo screen-la enna question irukku?"]
        ok = 0
        got = await one_session(settings, 9, cases, screen=SCREEN)
        for text, calls, said, _first, _closed in got or []:
            low = said.lower()
            good = bool(re.search(r"\bmm\b|\bcm\b|\bkm\b|length|unit|order", low)) and "which part" not in low \
                and "which question" not in low
            ok += good
            print(f"  screen {'PASS' if good else 'FAIL'} {calls} {text[:34]:34} {said[:130]}")
        print(f"SCREEN {ok}/{len(cases)}")
        failures += ok < len(cases)
    if "tb1" in parts:
        ok, seen = 0, {}
        for question, terms, unit in DEEP:
            kept: list = []
            got = await one_session(settings, 9, [question], keep=kept)
            _t, calls, said, first, _c = (got or [(question, [], "", None, False)])[-1]
            book, pages = read_pages(kept[-1][1] if kept else [], terms)
            found_in_book = any(t in book for t in terms)
            used = any(t in said.lower() for t in terms)
            good = found_in_book and used and bool(pages) and not REFUSALS.search(said)
            seen.setdefault(unit, []).append((question, pages))
            ok += good
            print(f"  tb1 {'PASS' if good else 'FAIL'} u{unit} pages {sorted(pages)[:4]} book_has_terms={found_in_book} "
                  f"answer_uses={used} {first}ms | {question[:44]} | {said[:80]}")
        distinct = [(u, v) for u, v in seen.items() if len(v) > 1]
        same = [u for u, v in distinct if len({tuple(sorted(p)) for _q, p in v}) < len(v)]
        print(f"TB1 {ok}/{len(DEEP)} deep questions read a page with the terms and answered from it; "
              f"units where two questions read the same pages: {same or 'none'}")
        failures += ok < len(DEEP) - 1 or bool(same)
        good_off = 0
        for question in OFF_BOOK:
            got = await one_session(settings, 9, [question])
            said = (got or [("", [], "", None, False)])[-1][2]
            fine = len(said) > 40 and not REFUSALS.search(said)
            good_off += fine
            print(f"  off-book {'PASS' if fine else 'FAIL'} {question[:30]:30} {said[:110]}")
        print(f"OFFBOOK {good_off}/{len(OFF_BOOK)} helpful with no refusal")
        failures += good_off < len(OFF_BOOK)
    if "subjects" in parts:  # one live session per question (16 in all)
        ok = 0
        for klass, subject, question, terms in SUBJECT_DEEP:
            kept: list = []
            got = await one_session(settings, klass, [question], keep=kept)
            if got is None:
                print("  subjects: no connection (quota?) - stopping")
                break
            _t, calls, said, first, _c = got[-1]
            results = kept[-1][1] if kept else []
            asked = [(n, (a or {}).get("subject")) for n, a, _r in results if n in BOOK_TOOLS]
            right_book = any(s == subject for _n, s in asked)
            book, pages = read_pages(results, terms)
            found_in_book = any(t in book for t in terms)
            used = any(t in said.lower() for t in terms) or (subject == "tamil" and bool(said))
            good = right_book and found_in_book and used and not REFUSALS.search(said)
            ok += good
            print(f"  {subject} c{klass} {'PASS' if good else 'FAIL'} tools={asked[:3]} pages={sorted(pages)[:3]} "
                  f"book_has_terms={found_in_book} answer_uses={used} {first}ms | {question[:40]} | {said[:80]}")
        print(f"SUBJECTS {ok}/{len(SUBJECT_DEEP)} read the right subject's book and answered from it")
        failures += ok < len(SUBJECT_DEEP) - 2
    if "misc" in parts:
        pid = base.student(settings, 9)
        results = []

        def stored() -> str:
            conn = db.connect(settings.db_file)
            try:
                row = conn.execute("SELECT talk_language, talk_extra FROM profiles WHERE id = ?", (pid,)).fetchone()
                return row[1] or row[0]
            finally:
                conn.close()

        kept: list = []
        got = await one_session(settings, 9, ["Can you speak in Malayalam?"], keep=kept)
        said = (got or [("", [], "", None, False)])[-1][2]
        called = any(n == "set_language" for n, _a, _r in (kept[-1][1] if kept else []))
        in_script = bool(re.search(r"[\u0d00-\u0d7f]", said)) and not re.search(r"theriyadhu|theriyala", said, re.I)
        ok = called and stored() == "malayalam" and in_script
        print(f"  malayalam {'PASS' if ok else 'FAIL'} tool_called={called} stored={stored()} "
              f"answers_in_malayalam_script={in_script} | {said[:90]}")
        results.append(ok)
        base_db = db.connect(settings.db_file)
        base_db.execute("UPDATE profiles SET talk_language = 'english', talk_extra = '' WHERE id = ?", (pid,))
        base_db.execute("UPDATE profiles SET talk_language = 'tanglish' WHERE id = ?", (pid,))
        base_db.commit()
        base_db.close()

        got = await one_session(settings, 9, ["la"])
        said = (got or [("", [], "", None, False)])[-1][2]
        short = len(said.split()) <= 14
        print(f"  noise {'PASS' if short else 'FAIL'} one syllable answered with: {said[:100]}")
        results.append(short)

        for _round in range(2):
            kept = []
            got = await one_session(settings, 9, ["photosynthesis"], keep=kept)
            looked = any(n in ("search_book", "open_topic", "open_unit") for n, _a, _r in (kept[-1][1] if kept else []))
            print(f"  lookup {'PASS' if looked else 'FAIL'} photosynthesis looked it up first: {looked}")
            results.append(looked)
        print(f"MISC {sum(results)}/{len(results)}")
        failures += sum(results) < len(results)
    if "switch" in parts:
        pid = base.student(settings, 9)

        def stored() -> str:
            conn = db.connect(settings.db_file)
            try:
                return conn.execute("SELECT talk_language FROM profiles WHERE id = ?", (pid,)).fetchone()[0]
            finally:
                conn.close()

        await one_session(settings, 9, ["what is pressure in simple words", "Is the sun a star?"])
        first = stored()
        await one_session(settings, 9, ["Thunai, English only please, no Tamil words"])
        second = stored()
        good = first == "tanglish" and second == "english"
        print(f"SWITCH {'PASS' if good else 'FAIL'} after plain English questions: {first}; "
              f"after an explicit request: {second}")
        failures += not good
    return 1 if failures else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if os.environ.get("KT_GEMINI_ADULT_TEST") != "1":
        print("owner testing only: set KT_GEMINI_ADULT_TEST=1")
        raise SystemExit(2)
    raise SystemExit(asyncio.run(main(set(sys.argv[1:]) or {"language", "end", "screen"})))
