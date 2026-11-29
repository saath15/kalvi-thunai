"""Language L1 eval: 10 switch cases through the talk prompt, live on Sarvam.

    KT_LIVE=1 python scripts/language_eval.py           (about 25 short Sarvam calls, under 1 rupee)
    python scripts/language_eval.py --dry-run           (the cases and the prompts, no calls)

Each case is a few student utterances. For every turn the script builds the same prompt the talk
mode sends (persona, pin rule, the LanguageState instruction), gets the reply from Sarvam, reads
the typed pin tag, updates the state as talk mode does and checks the reply's language from its
letters against the expected one. Spend is metered into the main checkout's logs/usage.jsonl.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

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
from app.brain.language import Intent, LanguageState, detect, matches  # noqa: E402
from app.voice.persona import system_instruction  # noqa: E402
from app.voice.talk import PIN_RULE, strip_pin  # noqa: E402

# (name, starting talk_language, [(utterance, expected reply language or "a|b")], setting change at turn)
CASES = [
    ("english stays english", "tanglish", [("what is a magnet", "english")]),
    ("tamil stays tamil", "tanglish", [("காந்தம் என்றால் என்ன", "tamil")]),
    ("tanglish stays mixed", "tamil", [("magnet பத்தி கொஞ்சம் சொல்லு", "tamil|tanglish")]),
    ("english then tamil", "tanglish", [("what is a magnet", "english"), ("அது எப்படி வேலை செய்யும்", "tamil|tanglish")]),
    ("tamil then english", "tanglish", [("காந்தம் என்றால் என்ன", "tamil|tanglish"), ("how does it work", "english")]),
    ("pin english", "tamil", [("english-la mattum pesu please", "english"), ("காந்தம் என்றால் என்ன", "english")]),
    ("pin then release", "tamil", [("english-la mattum pesu", "english"), ("eppadi venumnaalum pesu, normal-a pesu", "english|tanglish|tamil"),
                                   ("காந்தம் என்றால் என்ன", "tamil|tanglish")]),
    ("pin tamil from english", "english", [("please talk only in Tamil from now", "tamil|tanglish"), ("what is a magnet", "tamil|tanglish")]),
    ("setting change", "tamil", [("காந்தம் என்றால் என்ன", "tamil|tanglish"), ("SET:english", ""), ("காந்தம் எப்படி வேலை செய்யும்", "english")]),
    ("latin tanglish", "tamil", [("magnet-na enna, konjam sollu", "english|tanglish")]),
]


def ok(reply: str, expected: str) -> bool:
    return any(matches(reply, e) and (e != "tanglish" or detect(reply) in ("tamil", "tanglish"))
               for e in expected.split("|"))


def run_case(name, start, turns, *, live: bool) -> tuple[int, int, list[str]]:
    setting = {"v": start}
    st = LanguageState(setting=lambda: setting["v"])
    profile = SimpleNamespace(display_name="Kavya", klass=8, medium="tamil", talk_language=start)
    history: list[dict] = []
    passed = total = 0
    notes = []
    for text, expected in turns:
        if text.startswith("SET:"):
            setting["v"] = text[4:]
            continue
        st.heard(text)
        prof = SimpleNamespace(**{**vars(profile), "talk_language": st.target()})
        system = system_instruction(prof, [], tools=False) + "\n- " + PIN_RULE
        msgs = [{"role": "system", "content": system}, *history,
                {"role": "user", "content": f"({st.instruction()})\n{text}"}]
        if not live:
            notes.append(f"  [{name}] {text!r} -> {st.instruction()}")
            continue
        try:
            res = llm.complete(msgs, max_tokens=120, temperature=0.6, timeout=20, use_cache=False,
                               model="sarvam")
        except llm.LLMUnavailable as exc:
            notes.append(f"  [{name}] unavailable: {str(exc)[:80]}")
            continue
        reply, pin = strip_pin(res.text.strip())
        if pin:
            st.heard(text, Intent(language=None, pin=pin))
        st.check_reply(reply)
        history += [{"role": "user", "content": text}, {"role": "assistant", "content": reply}]
        total += 1
        good = ok(reply, expected)
        passed += good
        notes.append(f"  [{name}] {'PASS' if good else 'FAIL'} want {expected}, got {detect(reply)}"
                     f"{' pin=' + pin if pin else ''}: {reply[:70]!r}")
    return passed, total, notes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-inr", type=float, default=1.0)
    args = ap.parse_args()
    live = not args.dry_run
    if live and os.environ.get("KT_LIVE") != "1":
        print("live: set KT_LIVE=1 (spends Sarvam credit), or use --dry-run")
        return 2
    meter = usage.configure(MAIN / "logs", usage.DEFAULT_BUDGET_INR)
    start = meter.used_inr
    cases_passed = turns_passed = turns_total = 0
    for name, lang, turns in CASES:
        if live and meter.used_inr - start > args.max_inr:
            print("stopping: spend cap reached")
            break
        p, t, notes = run_case(name, lang, turns, live=live)
        print("\n".join(notes))
        turns_passed += p
        turns_total += t
        cases_passed += int(live and t > 0 and p == t)
    if live:
        print(f"cases passed: {cases_passed}/{len(CASES)}; turns passed: {turns_passed}/{turns_total}")
        print(f"this run added {meter.used_inr - start:.3f} rupees to the meter")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
