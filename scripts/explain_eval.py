"""Live check of the doubt answer path (POST /api/explain's ladder) on five why and how questions.
Owner testing on this computer only: it routes through Gemini the way the gate does.

    python scripts/explain_eval.py
"""
import os
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

os.environ["KT_NO_WARMUP"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
scratch = Path(tempfile.mkdtemp())
os.environ.update(DB_PATH=str(scratch / "a.db"), LOG_DIR=str(scratch))
from app import provider  # noqa: E402
from app.explain import Ladder  # noqa: E402

if os.environ.get("KT_GEMINI_ADULT_TEST") != "1":
    raise SystemExit("owner testing only: set KT_GEMINI_ADULT_TEST=1")
provider.use_gemini(True)
CASES = [
    ("Why does a ship float but an iron nail sinks?", ("buoyan", "densit", "displace", "upthrust", "upward")),
    ("Why does ice float on water?", ("densit", "lighter", "less dense", "expand")),
    ("What is the difference between mass and weight?", ("gravity", "kg", "newton", "matter")),
    ("How does a vernier caliper work?", ("vernier", "main scale", "zero")),
    ("Why do we see lightning before we hear thunder?", ("light", "sound", "speed")),
]
# the other subjects: each passes only with a page from the right book (topic id prefix)
SUBJECT_CASES = [
    ("What is a subset? Give an example from set language.", ("subset", "element"), "c9-mat"),
    ("What is a universal set?", ("universal", "all the elements", "all"), "c9-mat"),
    ("Who were the Harappans and where did they live?", ("harapp", "indus"), "c9-soc"),
    ("What was the Stone Age and how did people live in it?", ("stone", "tool", "hunt"), "c9-soc"),
    ("What is the poem Stopping by Woods about?", ("woods", "snow", "horse", "promise", "miles"), "c9-eng"),
    ("தமிழ்விடு தூது என்றால் என்ன?", ("தூது", "தமிழ்"), "c9-tam"),
]
BAD = re.compile(r"\b(source|sources|data|passage|sollunga|neenga)\b", re.I)
passed = 0
for question, terms in CASES:
    profile = NS(id=1, klass=9, medium="english", talk_language="tanglish", display_name="Kavya")
    ladder = Ladder(profile)
    exp = ladder.start(question, level=1)
    card = exp.card
    text = " ".join([card.short_answer if card else "", *(card.steps if card else []), *exp.sentences]).lower()
    said = " ".join(exp.sentences)
    asks_back = said.strip().endswith("?") and len(exp.sentences) <= 2
    good = bool(card) and any(t in text for t in terms) and not BAD.search(said) and card.title.lower() not in (
        "introduction", "-") and not asks_back
    passed += good
    print(f"{'PASS' if good else 'FAIL'} mode={getattr(exp, 'mode', '?')} title={card.title if card else None!r}")
    print("   ", said[:230].replace("\n", " "))
    print("    check:", (exp.check_question or "")[:100], "| pages:", [s.page for s in (card.sources if card else [])][:4])
print(f"EXPLAIN {passed}/{len(CASES)}")
sub_passed = 0
for question, terms, prefix in SUBJECT_CASES:
    tamil = prefix == "c9-tam"
    profile = NS(id=1, klass=9, medium="tamil" if tamil else "english", talk_language="tamil" if tamil else "tanglish",
                 display_name="Kavya")
    exp = Ladder(profile).start(question, level=1)
    card = exp.card
    text = " ".join([card.short_answer if card else "", *exp.sentences]).lower()
    book = [x for x in (card.sources if card else []) if x.kind == "book"]
    right_book = any(x.page and str(x.topic_id or x.chunk_id or "").replace("both-", "").replace("en-", "").replace("ta-", "")
                     .startswith(prefix) for x in book)
    good = bool(card) and right_book and any(t.lower() in text for t in terms)
    sub_passed += good
    print(f"{'PASS' if good else 'FAIL'} [{prefix}] title={card.title if card else None!r} pages={[x.page for x in book][:4]}")
    print("   ", " ".join(exp.sentences)[:230])
print(f"SUBJECTS {sub_passed}/{len(SUBJECT_CASES)}")
