"""Topic-pack contract and validators.

Compile contract (v4): the LLM writes each key idea (English and Tamil text, probe, terms) and
names the chunk it came from. CODE picks the evidence: the single sentence of that chunk that
best matches the idea (rapidfuzz partial_ratio against the idea's English and its Tamil text).
The idea is kept only when that best score is >= IDEA_MIN (60: the idea is a paraphrase, not a
quote). The stored quote is therefore a verbatim book sentence by construction. Prerequisite
links use the same sentence picker on the chunk the model cites for them.

Stories (rule v2): 60-110 Tamil words (about 40-70 s of audio), covering the section's 3-4 most
important key ideas, listed in "covers"; no facts beyond the section; approved:false until a
teacher approves; empty audio slot filled by the voice side on first request.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from rapidfuzz import fuzz

from .translit import is_tamil

EVIDENCE_MIN = 90       # quote-vs-text match used for legacy quotes and exact checks
IDEA_MIN = 60           # idea paraphrase vs its best book sentence
PREREQ_MIN = 60
MAX_QUOTE_WORDS = 40    # a longer book sentence is cut to its best-matching 30-word window
STORY_WORDS = (60, 110)
STORY_COVERS = (3, 4)
LATIN_TERM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '\-]*$")


def norm(text: str) -> str:
    text = text.replace("­", "").replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    text = text.replace("^", "")  # superscripts are marked "^" in the book text (x^2)
    return re.sub(r"\s+", " ", text).strip().lower()


def evidence_score(quote: str, chunk_text: str) -> float:
    if not quote or not chunk_text:
        return 0.0
    return fuzz.partial_ratio(norm(quote), norm(chunk_text))


# ---- sentence picker -----------------------------------------------------------------------

def chunk_sentences(text: str) -> list[str]:
    from .chunk import sentences

    return [s for s in sentences(text) if len(s.split()) >= 4 and s in text]


def _windows(sentence: str, size: int = 30, step: int = 10) -> list[str]:
    words = sentence.split(" ")
    if len(words) <= MAX_QUOTE_WORDS:
        return [sentence]
    return [" ".join(words[i:i + size]) for i in range(0, max(1, len(words) - size + 1), step)]


def pick_sentence(chunk_text: str, *texts: str) -> tuple[Optional[str], float]:
    """Best verbatim sentence (or 30-word window of a long one) of the chunk for these texts."""
    best, best_score = None, 0.0
    targets = [norm(t) for t in texts if t and t.strip()]
    for s in chunk_sentences(chunk_text):
        for w in _windows(s):
            ns = norm(w)
            score = max((fuzz.partial_ratio(t, ns) for t in targets), default=0.0)
            if score > best_score:
                best, best_score = w, score
    return best, round(best_score, 1)


# ---- prompts -------------------------------------------------------------------------------

IDEAS_RULES = """You turn sections of a Tamil Nadu State Board Science textbook into study packs for a Tamil voice tutor.
Rules:
- Use ONLY facts stated in the given chunks. No outside facts, no examples the book does not give.
- 4 to 6 key ideas per section when the section really has that many distinct ideas; fewer if it does not. Never pad.
- "en": one plain English sentence in YOUR OWN WORDS that a student of this class can say. Stay close to the book's wording so it can be traced back.
- "chunk_id": the id of the chunk the idea comes from (one chunk). Optionally "sentence": the 0-based index of the sentence in that chunk.
- "ta": the same idea in simple spoken Tamil (Tamil script; English science words may stay in Latin script in brackets).
- "probe_ta": one short curious question in Tamil script that a younger student would ask to check this idea (for example "ஆனா செடிக்குத் தண்ணீர் எங்கிருந்து வருது?").
- "terms": 1-4 English science words (Latin letters only) a student would say when explaining this idea.
- "terms_list": important terms of the section with English and Tamil; prefer the Tamil words from the provided glossary exactly; set "source" to "glossary" when taken from it, else "llm".
- "prerequisites": earlier sections (ONLY from the list given under that section) this section builds on: the section id, a one-line reason in English, and the chunk_id of THIS section where the dependence shows (for example it uses a term defined earlier). Empty list if none.
- "title_ta": the section title in Tamil script.
- Do not quote the book; the program finds the supporting sentence itself.
"""

IDEAS_SCHEMA = ('Return JSON only: {"sections": [{"section_id": "...", "title_ta": "...", '
                '"key_ideas": [{"en": "...", "ta": "...", "probe_ta": "...", "terms": ["..."], '
                '"chunk_id": "...", "sentence": 0}], "terms_list": [{"en": "...", "ta": "...", '
                '"source": "glossary|llm"}], "prerequisites": [{"section_id": "...", "reason": "...", '
                '"chunk_id": "..."}]}]}')

STORY_SYSTEM = """You write one short spoken Tamil story for a school voice tutor in Tamil Nadu.
Rules:
- About 90 Tamil words: at least 60 and at most 110 words (stories outside 60-110 words are rejected). Write 10 to 12 sentences of 7 to 10 words each; count them before answering.
- One everyday Tamil Nadu place (kitchen, bus stop, market, cricket ground, village well, school garden...).
- Cover the 3 or 4 MOST important key ideas given, in their order, and list their ids in "covers". Do not try to cover every idea.
- Add NO fact that is not in the key ideas. Simplify, never contradict.
- Simple spoken Tamil in Tamil script; English science terms may appear in Latin letters.
Return JSON only: {"setting": "...", "covers": ["<idea id>", ...], "sentences": [{"ta": "...", "idea_ids": ["..."]}]}"""


def story_messages(title: str, ideas: list[dict], retry_words: Optional[int] = None) -> list:
    lines = [f"TOPIC: {title}", "KEY IDEAS (most important first):"]
    lines += [f"- {i['id']}: {i['en']} / {i['ta']}" for i in ideas]
    if retry_words is not None:
        lines.append(f"Your previous story had {retry_words} Tamil words. Rewrite it to about 90 words in 10-12 sentences "
                     f"(60-110), covering 3-4 of the ideas above.")
    return [{"role": "system", "content": STORY_SYSTEM}, {"role": "user", "content": "\n".join(lines)}]


# ---- validation ----------------------------------------------------------------------------

def _clean_terms(terms) -> list[str]:
    out = []
    for t in terms or []:
        t = re.sub(r"\s+", " ", str(t)).strip().strip(".,;")
        if t and LATIN_TERM.match(t) and t.lower() not in [o.lower() for o in out]:
            out.append(t)
    return out[:4]


def validate_ideas(raw: dict, chunks_by_id: dict[str, dict], section_id: str,
                   earlier_ids: set[str], question_ids: set[str] = frozenset()) -> tuple[dict, list[dict]]:
    """Return (clean, dropped). Evidence is picked by code; every drop carries a reason."""
    own = {cid: c for cid, c in chunks_by_id.items() if c["section_id"] == section_id}
    dropped: list[dict] = []
    ideas = []
    for idea in raw.get("key_ideas") or []:
        en = str(idea.get("en", "")).strip()
        ta, probe = str(idea.get("ta", "")).strip(), str(idea.get("probe_ta", "")).strip()
        terms = _clean_terms(idea.get("terms"))
        cid = str(idea.get("chunk_id", "")).strip()
        reason = None
        if not en:
            reason = "empty en"
        elif not (is_tamil(ta) and is_tamil(probe)):
            reason = "ta or probe_ta is not in Tamil script"
        elif not terms:
            reason = "no Latin-script terms"
        best = (None, 0.0, None)
        if reason is None:
            cands = [own[cid]] if cid in own else list(own.values())
            for c in cands:
                s, score = pick_sentence(c["text"], en, ta)
                if score > best[1]:
                    best = (s, score, c)
            if best[0] is None or best[1] < IDEA_MIN:
                # the model may have named a neighbouring chunk: look across the section
                for c in own.values():
                    s, score = pick_sentence(c["text"], en, ta)
                    if score > best[1]:
                        best = (s, score, c)
            if best[0] is None or best[1] < IDEA_MIN:
                reason = f"no book sentence matches the idea (best partial_ratio {best[1]:.0f} < {IDEA_MIN})"
        if reason:
            dropped.append({"what": "key_idea", "en": en, "reason": reason, "chunk_id": cid})
            continue
        sentence, score, chunk = best
        ideas.append({"en": en, "ta": ta, "probe_ta": probe, "terms": terms, "evidence": sentence,
                      "chunk_id": chunk["id"], "page": chunk["printed_page"], "evidence_score": score,
                      "evidence_picked_by": "code"})
    uniq: list[dict] = []
    for i in ideas:
        if any(fuzz.token_set_ratio(i["en"], u["en"]) >= 92 for u in uniq):
            dropped.append({"what": "key_idea", "en": i["en"], "reason": "duplicate of another idea"})
            continue
        uniq.append(i)
    if len(uniq) > 6:
        for extra in uniq[6:]:
            dropped.append({"what": "key_idea", "en": extra["en"], "reason": "more than 6 ideas"})
        uniq = uniq[:6]

    prereqs = []
    for p in raw.get("prerequisites") or []:
        sid = str(p.get("section_id", "")).strip()
        why = str(p.get("reason", "")).strip()
        cid = str(p.get("chunk_id", "")).strip()
        if sid not in earlier_ids:
            dropped.append({"what": "prerequisite", "section_id": sid, "reason": "not an earlier section"})
            continue
        cands = [own[cid]] if cid in own else list(own.values())
        best = (None, 0.0, None)
        for c in cands:
            s, score = pick_sentence(c["text"], why, str(p.get("evidence", "")))
            if score > best[1]:
                best = (s, score, c)
        if best[0] is None or best[1] < PREREQ_MIN:
            dropped.append({"what": "prerequisite", "section_id": sid,
                            "reason": f"no sentence of this section supports the link (best {best[1]:.0f} < {PREREQ_MIN})"})
            continue
        prereqs.append({"section_id": sid, "reason": why, "evidence": best[0], "chunk_id": best[2]["id"],
                        "evidence_score": best[1]})
    terms_list = []
    for t in raw.get("terms_list") or []:
        en = re.sub(r"\s+", " ", str(t.get("en", ""))).strip()
        ta = str(t.get("ta", "")).strip()
        if en and LATIN_TERM.match(en) and is_tamil(ta):
            terms_list.append({"en": en, "ta": ta, "source": t.get("source", "llm")})
    title_ta = str(raw.get("title_ta", "")).strip()
    return {"title_ta": title_ta if is_tamil(title_ta) else "", "key_ideas": uniq,
            "terms": terms_list, "prerequisites": prereqs, "exercise_question_ids": []}, dropped


def tamil_words(text: str) -> int:
    return len([w for w in text.split() if w.strip(".,!?;:\"'()")])


def validate_story(raw: dict, idea_ids: list[str]) -> tuple[Optional[dict], Optional[dict]]:
    """(story, None) or (None, drop-record). Rule: 60-110 Tamil words, covers 3-4 real ideas."""
    sentences = [{"ta": str(x.get("ta", "")).strip(),
                  "idea_ids": [i for i in x.get("idea_ids") or [] if i in idea_ids]}
                 for x in raw.get("sentences") or [] if str(x.get("ta", "")).strip()]
    text = " ".join(x["ta"] for x in sentences)
    words = tamil_words(text)
    covers = [i for i in raw.get("covers") or [] if i in idea_ids]
    tagged = {i for x in sentences for i in x["idea_ids"]}
    need = min(STORY_COVERS[0], len(idea_ids))
    reason = None
    if not is_tamil(text):
        reason = "not Tamil script"
    elif not (STORY_WORDS[0] <= words <= STORY_WORDS[1]):
        reason = f"{words} words, outside {STORY_WORDS}"
    elif not (need <= len(set(covers)) <= STORY_COVERS[1]):
        reason = f"covers {len(set(covers))} ideas, needs {need}-{STORY_COVERS[1]}"
    elif not set(covers) <= tagged:
        reason = f"covers lists ideas no sentence explains: {sorted(set(covers) - tagged)}"
    if reason:
        return None, {"what": "story", "setting": raw.get("setting"), "reason": reason, "words": words}
    return {"setting": str(raw.get("setting", "")).strip(), "covers": list(dict.fromkeys(covers)),
            "sentences": sentences, "word_count": words, "approved": False, "approved_by": None,
            "audio": None}, None


def validate_stories(raw: dict, idea_ids: list[str]) -> tuple[list[dict], list[dict]]:
    """Accepts {"stories": [...]} (batched output) or a single story object."""
    items = raw.get("stories") if isinstance(raw.get("stories"), list) else [raw]
    stories, dropped = [], []
    for s in items:
        ok, drop = validate_story(s if isinstance(s, dict) else {}, idea_ids)
        (stories.append(ok) if ok else dropped.append(drop))
    return stories, dropped


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
