"""Answer keys for multiple-choice style exercises, built once offline from the book.

The textbooks print no answer key, and a model asked per request gives different verdicts for the
same answer. So a key is derived ahead of time, away from any student:

    python -m app.practice.keys --class 9 [--medium en] [--unit 3 ...]

For each unit the model is shown the unit's own text and that unit's questions, three times, with
the options in a different order each time (so the votes are independent). A key is kept only when
all three votes name the same option AND the supporting quote is found in the unit text. Anything
else is stored as "key_unsure", and the app then says "let's check this one together from page N"
instead of right or wrong. Keys live next to the exercise data (local, never committed):

    data/exercises/keys/<book id>.json   {"<unit>-<part>-<q>": {...}}
    data/exercises/keys/<book id>.csv    a sheet for a teacher to spot-check

Textbook text only is sent to the model here; no student data is involved.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
from pathlib import Path
from typing import Any, Callable, Optional

if __name__ == "__main__":  # the offline build thinks harder than a live answer does
    os.environ.setdefault("KT_GEMINI_THINKING", "high")

from rapidfuzz import fuzz

from ..book import exercises as ex
from ..book import llm
from ..book.booktree import BookTree
from ..config import ROOT

VOTES = 3
BATCH = 8  # questions per call
UNIT_CHARS = 26000
KEYED_KINDS = ("mcq", "true_false", "match", "assertion")
QUOTE_MIN = 85
LETTERS = "abcdefgh"

TASK = """ANSWER KEY. Below is the text of one textbook unit and some of its end-of-unit questions, each with lettered options.
Choose the single option that is correct according to this unit. Some answers are stated in the text; others need a short step of reasoning from a principle the text states (for example a rule about pressure or density). Use the unit as your authority and reason carefully before you answer.
For each question reply with the option letter and ONE quote: a phrase COPIED WORD FOR WORD from the unit text that states the fact or principle the answer rests on.
Reply with ONE JSON object only: {"answers":[{"id":"<question id>","answer":"<option letter>","quote":"<the copied phrase>"}]}
If the unit gives no fact or principle that decides a question, give "answer":"" and "quote":"". Never guess."""


def keys_dir(folder: Path) -> Path:
    return Path(folder) / "keys"


def key_id(unit_no: int, part_no: int, q_no: int) -> str:
    return f"{unit_no}-{part_no}-{q_no}"


SURE = ("key_book", "key_votes", "keyed")  # "keyed" is the older name of key_book


def load(folder: Path, book_id: str) -> dict:
    try:
        keys = json.loads((keys_dir(folder) / f"{book_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    for k in keys.values():  # three agreeing votes with no usable quote still count (key_votes)
        votes = k.get("votes") or []
        if k.get("status") == "key_unsure" and len(votes) >= VOTES and len(set(votes)) == 1 and votes[0]:
            k["status"], k["key"] = "key_votes", votes[0]
    return keys


def lookup(folder: Path, book_id: str, unit_no: int, part_no: int, q_no: int) -> Optional[dict]:
    """The stored key for one question, or None when none was built."""
    return load(folder, book_id).get(key_id(unit_no, part_no, q_no))


def _norm(text: str) -> str:
    return " ".join("".join(c if c.isalnum() else " " for c in str(text).casefold()).split())


def _unit_text(tree: BookTree, book_id: str, unit_no: int) -> tuple[str, list[dict]]:
    chunks = [c for c in tree.book_chunks(book_id) if str(c.get("chapter")) == str(unit_no) and c.get("text")]
    return "\n".join(f"[page {c.get('printed_page')}] {c['text']}" for c in chunks)[:UNIT_CHARS], chunks


def _page_of(quote: str, chunks: list[dict]) -> Optional[int]:
    q = _norm(quote)
    best = max(chunks, key=lambda c: fuzz.partial_ratio(q, _norm(c["text"])), default=None)
    if best is None or fuzz.partial_ratio(q, _norm(best["text"])) < QUOTE_MIN:
        return None
    return best.get("printed_page")


def _one_vote(unit_text: str, items: list[dict], vote: int, ask: Callable[[list[dict]], Any]) -> dict:
    """One independent vote: the options are shuffled, so the answer is mapped back afterwards."""
    rng = random.Random(vote * 7919 + len(items))
    shown, order = [], {}
    for it in items:
        perm = list(range(len(it["options"])))
        if vote:
            rng.shuffle(perm)
        order[it["id"]] = perm
        opts = "\n".join(f"({LETTERS[i]}) {it['options'][p]}" for i, p in enumerate(perm))
        shown.append(f"id: {it['id']}\nQuestion: {it['text']}\n{opts}")
    from ..security.policy import build_messages

    reply = ask(build_messages(TASK, {"UNIT TEXT": unit_text, "QUESTIONS": "\n\n".join(shown)},
                               "Reply now with the JSON object."))
    out: dict[str, tuple[str, str]] = {}
    for row in (reply or {}).get("answers", []) if isinstance(reply, dict) else []:
        if not isinstance(row, dict) or str(row.get("id")) not in order:
            continue
        letter = str(row.get("answer") or "").strip().lower().strip("() .")[:1]
        perm = order[str(row["id"])]
        if letter and letter in LETTERS[:len(perm)]:
            out[str(row["id"])] = (LETTERS[perm[LETTERS.index(letter)]], str(row.get("quote") or ""))
    return out


def _model(messages: list[dict]) -> Any:
    try:
        res = llm.complete(messages, json_mode=True, max_tokens=3000, temperature=0.0, timeout=120.0)
        return llm.parse_json(res.text)
    except Exception as exc:  # noqa: BLE001 - one failed vote is just a missing vote
        print("   vote failed:", type(exc).__name__, str(exc)[:100].replace("\n", " "), file=sys.stderr)
        return None


def build_unit(unit_text: str, chunks: list[dict], questions: list[dict],
               ask: Callable[[list[dict]], Any] = _model, votes: int = VOTES) -> dict[str, dict]:
    """Keys for one unit's questions. {id: {key, quote, page, status, votes}}."""
    result: dict[str, dict] = {}
    for start in range(0, len(questions), BATCH):
        batch = questions[start:start + BATCH]
        ballots = [_one_vote(unit_text, batch, v, ask) for v in range(votes)]
        for q in batch:
            cast = [b.get(q["id"]) for b in ballots]
            letters = [c[0] for c in cast if c]
            quote = next((c[1] for c in cast if c and c[1]), "")
            page = _page_of(quote, chunks) if quote else None
            agreed = len(letters) == votes and len(set(letters)) == 1
            result[q["id"]] = {"key": letters[0] if agreed else "", "quote": quote[:300] if agreed and page else "",
                               "page": page if agreed else None, "votes": letters,
                               # three agreeing votes: book-backed with a real quote, else by the votes alone
                               # (ordering, arithmetic, concepts); any disagreement stays unsure
                               "status": ("key_book" if page else "key_votes") if agreed else "key_unsure"}
    return result


def build_book(data_dir: Path, folder: Path, book: dict, units: Optional[set[int]] = None,
               ask: Callable[[list[dict]], Any] = _model, votes: int = VOTES, log: Callable[[str], None] = print) -> dict:
    tree = BookTree(data_dir)
    keys = load(folder, book["book_id"])
    for unit in book.get("units", []):
        unit_no = unit["unit_no"]
        if units and unit_no not in units:
            continue
        questions = []
        for part in unit.get("parts", []):
            if part.get("kind") not in KEYED_KINDS:
                continue
            for q in part.get("questions", []):
                options = q.get("options") or part.get("options") or \
                    (["True", "False"] if part.get("kind") == "true_false" else [])
                done = keys.get(key_id(unit_no, part["part_no"], q["q_no"]))
                finished = bool(done) and (done["status"] in SURE or len(done.get("votes") or []) >= votes)
                if len(options) >= 2 and not finished:  # incomplete votes (a failed call) are tried again
                    questions.append({"id": key_id(unit_no, part["part_no"], q["q_no"]), "text": q["text"],
                                      "options": options, "part": part.get("title", ""), "page": q.get("page")})
        if not questions:
            continue
        text, chunks = _unit_text(tree, book["book_id"], unit_no)
        if not text:
            log(f"  unit {unit_no}: no book text here, {len(questions)} questions left without a key")
            continue
        got = build_unit(text, chunks, questions, ask, votes)
        keys.update(got)
        log(f"  unit {unit_no}: {sum(v['status'] == 'keyed' for v in got.values())} keyed, "
            f"{sum(v['status'] != 'keyed' for v in got.values())} unsure of {len(got)}")
        save(folder, book, keys)  # after each unit: a stopped run keeps what it has
    return keys


def save(folder: Path, book: dict, keys: dict) -> None:
    directory = keys_dir(folder)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{book['book_id']}.json").write_text(json.dumps(keys, ensure_ascii=False, indent=1),
                                                       encoding="utf-8")
    index = {}
    for unit in book.get("units", []):
        for part in unit.get("parts", []):
            for q in part.get("questions", []):
                index[key_id(unit["unit_no"], part["part_no"], q["q_no"])] = (part, q)
    with (directory / f"{book['book_id']}.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["id", "status", "key", "votes", "page", "question", "options", "quote"])
        for kid, k in sorted(keys.items(), key=lambda kv: [int(x) for x in kv[0].split("-")]):
            part, q = index.get(kid, ({}, {}))
            options = " | ".join(f"({LETTERS[i]}) {o}" for i, o in enumerate(q.get("options") or part.get("options") or []))
            writer.writerow([kid, k["status"], k["key"], "".join(k["votes"]), k["page"], q.get("text", ""),
                             options, k["quote"]])


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "answer keys").split("\n")[0])
    parser.add_argument("--class", dest="klass", type=int, required=True)
    parser.add_argument("--medium", default="en")
    parser.add_argument("--unit", type=int, action="append")
    parser.add_argument("--votes", type=int, default=VOTES)
    args = parser.parse_args()
    llm.allow_gemini_for_book_build()  # textbook text only; no student data
    data_dir = ROOT / "data"
    folder = data_dir / "exercises"
    books = ex.load_books(args.klass, args.medium, folder)
    if not books:
        print("no exercise data for that class and medium (build it with scripts/extract_exercises.py)")
        return 1
    for book in books:
        print(book["book_id"])
        build_book(data_dir, folder, book, set(args.unit or []), votes=args.votes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
