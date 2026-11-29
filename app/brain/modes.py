"""Study modes on top of the lesson (spec situations C, D, F, H; G is in the lesson itself).

    mode "lesson"       the teach-back lesson (default)
    mode "doubt"        C homework doubt: grounded answer, then a one-line teach-back
    mode "exercise"     D book exercise: step-by-step hints, the full answer after 2 tries
    mode "revision"     F exam-eve revision: one line per idea over a chapter, weakest first
    mode "exam_answer"  H the student's explanation plus the book as a 2- or 5-mark answer
"""

from __future__ import annotations

from typing import Any, Optional

from ..book.store import PackNotFound
from .content import Idea, Topic
from .explain import field as xfield
from .lesson import Lesson, LessonResult, LessonStop, Left, IdeaState
from .listen import TurnSpec, probe_spec
from .understand import StudyHelp

MAX_REVISION_IDEAS = 8
MODES = ("lesson", "doubt", "exercise", "revision", "exam_answer")


async def run_mode(lesson: Lesson, start: dict) -> LessonResult:
    mode = str(start.get("mode") or "lesson")
    if mode == "lesson" or mode not in MODES:
        return await lesson.run(start)
    runner = {"doubt": doubt, "exercise": exercise, "revision": revision,
              "exam_answer": exam_answer}[mode]
    try:
        await runner(lesson, start)
    except Left as left:
        lesson.result.stopped = f"left:{left.command.action}"
    except LessonStop as stop:
        lesson.result.stopped = str(stop) or "stopped"
        try:
            await lesson.say("lesson_stop")
        except LessonStop:
            pass
    finally:
        if lesson.listening:
            try:
                await lesson.voice.unlisten()
            except Exception:
                pass
            lesson.listening = False
        await lesson.emit("done", stopped=lesson.result.stopped, saved=lesson.result.saved,
                          topic_id=lesson.result.topic_id, mode=mode)
    return lesson.result


def _study(lesson: Lesson) -> StudyHelp:
    help_ = getattr(lesson, "study", None)
    if help_ is None:
        help_ = StudyHelp()
        lesson.study = help_
    return help_


def _session(lesson: Lesson, topic_id: str, kind: str, sessions: dict) -> Optional[int]:
    if lesson.progress is None or lesson.profile_id is None:
        return None
    if topic_id not in sessions:
        sessions[topic_id] = lesson.progress.start_session(lesson.profile_id, topic_id, kind)
    return sessions[topic_id]


def _close(lesson: Lesson, sessions: dict) -> None:
    if lesson.progress is None:
        return
    for sid in sessions.values():
        lesson.progress.end_session(sid)
    if sessions:
        lesson.result.saved = True


async def _topic(lesson: Lesson, start: dict) -> Topic:
    if start.get("topic_id"):
        return lesson.library.topic(str(start["topic_id"]))
    topic = await lesson.choose_topic(start)
    if topic is None:
        raise LessonStop("no_topic")
    return topic


async def _one_line(lesson: Lesson, topic: Topic, kind: str, sessions: dict,
                    idea_ids: Optional[list[str]] = None) -> None:
    """'ippo nee oru line-la sollu': a short teach-back scored like the lesson. Only ideas the
    student actually said are recorded (a one-liner is not expected to cover everything)."""
    await lesson.set_step("one_line", topic_id=topic.id)
    turn, _ = await lesson.ask(lambda: lesson.say("doubt_teachback"), probe_spec(lesson.t),
                               "Say it back in one line.", interpret=True)
    if not turn.text.strip():
        await lesson.say("nice_try")
        return
    result = await lesson.score(topic, turn.text, idea_ids)
    await lesson.emit_scores(result)
    said = [s for s in result.ideas if s.status != "missing"]
    sid = _session(lesson, topic.id, kind, sessions) if said else None
    for s in said:
        if sid is not None:
            lesson.progress.record_idea(sid, s.idea_id, s.status, s.evidence or None)
    best = next((s for s in result.ideas if s.status == "covered" and s.evidence), None)
    if best:
        await lesson.say("praise", idea=" ".join(best.evidence.split()[:8]))
    else:
        await lesson.say("nice_try")


# ---- C: homework doubt -------------------------------------------------------------------------
async def doubt(lesson: Lesson, start: dict) -> None:
    question = str(start.get("question") or start.get("request") or "").strip()
    await lesson.set_step("doubt")
    if not await lesson.ensure_listening(lesson._search_terms()):
        await lesson.emit("stt_down", cards=lesson.library.cards_for(lesson.profile), retry=True)
    if not question:
        turn, _ = await lesson.ask(lambda: lesson.say("greeting_anon"), probe_spec(lesson.t), "",
                                   interpret=False)
        question = turn.text.strip()
        if not question:
            raise LessonStop("no_question")
    if lesson._is_distress(question):
        await lesson.distress()
        return
    sessions: dict = {}
    topic_id: Optional[str] = None
    exp = None
    if lesson.ladder_factory is not None:
        _, exp = await lesson._ladder(None, None, question)
    if exp is not None:
        if xfield(exp, "refusal") == "distress":
            await lesson.distress()
            return
        await lesson.present(exp)
        if xfield(exp, "refusal") or xfield(exp, "honest_refusal"):
            return
        cites = [c for c in xfield(exp, "citations", []) or []]
        topic_id = next((xfield(c, "topic_id") for c in cites if xfield(c, "topic_id")), None)
    else:
        ans = await lesson.run_fn(_book_doubt, lesson, question)
        await lesson.emit("doubt_answer", **{k: ans.get(k) for k in (
            "answer", "in_book", "grounded", "pages", "nearest_topic", "chunk_ids")})
        if ans.get("answer"):
            await lesson.speak(ans["answer"])
        if not ans.get("in_book") or not ans.get("grounded"):
            return
        near = ans.get("nearest_topic") or {}
        topic_id = near.get("id")
    if not topic_id:
        return
    try:
        topic = lesson.library.topic(topic_id)
    except (PackNotFound, KeyError):
        return
    lesson.topic = topic
    lesson.result.topic_id = topic.id
    await lesson.ensure_listening(topic.keyterms())
    await _one_line(lesson, topic, "doubt", sessions)
    _close(lesson, sessions)


def _book_doubt(lesson: Lesson, question: str) -> dict:
    """The grounded doubt answer from app/book/doubt.py (cites the printed page; honest
    "idhu unga book-la illa" when it is not in the syllabus)."""
    finder = getattr(lesson, "doubt_answer", None)
    if finder is not None:
        return finder(question)
    from ..book import doubt as doubt_mod

    store = lesson.library.store
    index = lesson.library._index_getter() if lesson.library._index_getter else None
    if index is None:
        return {"answer": doubt_mod.NOT_IN_BOOK_TA, "in_book": False, "grounded": False}

    def lookup(chunk_id: str):
        t = store.topic_for_chunk(index.chunk(chunk_id))
        return store.card(t) if t else None

    return doubt_mod.answer(index, question, topic_lookup=lookup)


# ---- D: book exercise question -------------------------------------------------------------
async def exercise(lesson: Lesson, start: dict) -> None:
    topic = await _topic(lesson, start)
    lesson.topic = topic
    lesson.result.topic_id = topic.id
    q = next((x for x in topic.exercise_questions if x.get("id") == start.get("exercise_id")), None)
    q = q or (topic.exercise_questions[0] if topic.exercise_questions else None)
    if q is None:
        raise LessonStop("no_exercise")
    await lesson.set_step("exercise", question_id=q.get("id"))
    await lesson.emit("exercise", question=q.get("text"), page=q.get("printed_page"),
                      question_id=q.get("id"))
    help_ = await lesson.run_fn(_study(lesson).exercise, topic, str(q.get("text", "")),
                                lesson.profile_context)
    if help_ is None:
        raise LessonStop("no_help")
    await lesson.ensure_listening(topic.keyterms())
    sessions: dict = {}
    tries = 0
    hints = list(help_["hints"])
    for n, hint in enumerate(hints):
        intro = "exercise_intro" if n == 0 else "exercise_hint"
        await lesson.emit("hint", index=n + 1, total=len(hints), text=hint)

        async def prompt(intro=intro, hint=hint) -> str:
            await lesson.say(intro)
            return await lesson.speak(hint)

        turn, reply = await lesson.ask(prompt, probe_spec(lesson.t), f"Hint {n + 1} for the exercise")
        if (turn.control or {}).get("action") == "show_answer" or (reply and reply.wants_answer):
            break
        if turn.text.strip():
            tries += 1
            result = await lesson.score(topic, turn.text, help_["idea_ids"])
            await lesson.emit_scores(result)
            sid = _session(lesson, topic.id, "exercise", sessions)
            for s in result.ideas:
                if s.status != "missing" and sid is not None:
                    lesson.progress.record_idea(sid, s.idea_id, s.status, s.evidence or None)
            if all(s.status == "covered" for s in result.ideas):
                await lesson.say("gap_right")
                _close(lesson, sessions)
                return
        if tries >= 2:
            break
    # After 2 tries (or when asked): the full answer, on screen and spoken.
    await lesson.emit("exercise_answer", text=help_["answer"], page=q.get("printed_page"),
                      question_id=q.get("id"))
    await lesson.say("exercise_answer")
    await lesson.speak(help_["answer"])
    _close(lesson, sessions)


# ---- F: exam-eve revision ------------------------------------------------------------------
def revision_order(lesson: Lesson, topics: list[Topic]) -> list[tuple[Topic, Idea]]:
    """Weakest ideas first (ProgressStore.weakest), then ideas never tried, in book order."""
    pairs = [(t, i) for t in topics for i in t.ideas]
    if lesson.progress is None or lesson.profile_id is None:
        return pairs
    weak = lesson.progress.weakest(lesson.profile_id, limit=200, topic_ids=[t.id for t in topics])
    rank = {w["idea_id"]: n for n, w in enumerate(weak)}
    tried = [p for p in pairs if p[1].id in rank]
    new = [p for p in pairs if p[1].id not in rank]
    return sorted(tried, key=lambda p: rank[p[1].id]) + new


async def revision(lesson: Lesson, start: dict) -> None:
    topic = await _topic(lesson, start)
    topics = lesson.library.chapter_topics(topic)
    lesson.topic = topic
    lesson.result.topic_id = topic.id
    order = revision_order(lesson, topics)[:MAX_REVISION_IDEAS]
    await lesson.set_step("revision", chapter=topic.chapter, ideas=[i.id for _, i in order])
    await lesson.ensure_listening(sorted({k for t in topics for k in t.keyterms()})[:50])
    await lesson.say("revision_intro")
    sessions: dict = {}
    for n, (t, idea) in enumerate(order):
        lesson.current_idea = idea
        await lesson.emit("revision_item", index=n + 1, total=len(order), idea_id=idea.id,
                          topic_id=t.id)
        spec = TurnSpec("probe", end_silence_s=lesson.t.short_end_s + 1,
                        no_answer_s=lesson.t.probe_no_answer_s, max_s=30.0)
        turn, _ = await lesson.ask(lambda idea=idea: lesson.speak(idea.probe_ta), spec,
                                   f"Revision question: {idea.probe_ta}")
        if turn.text.strip():
            result = await lesson.score(t, turn.text, [idea.id])
            s = result.get(idea.id)
            status, evidence = (s.status, s.evidence) if s else ("missing", "")
        else:
            status, evidence = "missing", ""
        await lesson.emit("idea_update", idea_id=idea.id, status=status)
        lesson.result.ideas.append(IdeaState(idea, status, status, evidence))
        sid = _session(lesson, t.id, "revision", sessions)
        if sid is not None:
            lesson.progress.record_idea(sid, idea.id, status, evidence or None)
        if status == "covered":
            await lesson.say("gap_right")
        else:
            await lesson.speak(idea.ta)  # the book's line, quickly, and on to the next
    await lesson.emit("idea_map", topic=topic.card(), page=topic.page, ideas=[
        {"idea_id": s.idea.id, "en": s.idea.en, "ta": s.idea.ta, "status": s.status,
         "first_status": s.first_status, "evidence": s.evidence, "page": s.idea.page}
        for s in lesson.result.ideas], gaps=[])
    await lesson.say("revision_done")
    _close(lesson, sessions)


# ---- H: exam answer ------------------------------------------------------------------------
async def exam_answer(lesson: Lesson, start: dict) -> None:
    topic = await _topic(lesson, start)
    lesson.topic = topic
    lesson.result.topic_id = topic.id
    marks = 5 if int(start.get("marks") or 2) >= 5 else 2
    await lesson.set_step("exam_answer", marks=marks)
    await lesson.ensure_listening(topic.keyterms())
    spec = TurnSpec("teach", end_silence_s=lesson.t.end_silence_s, max_s=120.0,
                    no_answer_s=lesson.t.offer_s)
    turn, _ = await lesson.ask(lambda: lesson.say("exam_answer_ask"), spec,
                               "Explain the topic in your own words.", interpret=False)
    await lesson.voice.say("thinking")
    medium = str(lesson.profile.get("medium") or "tamil")
    text = await lesson.run_fn(_study(lesson).exam_answer, topic, turn.text, marks, medium,
                               lesson.profile_context)
    if not text:
        raise LessonStop("no_answer")
    # A text event to read, not spoken.
    await lesson.emit("exam_answer", text=text, marks=marks, medium=medium,
                      pages=topic.pages or ([topic.page] if topic.page else []), topic=topic.card())
    await lesson.say("exam_answer_ready")
    sessions: dict = {}
    if turn.text.strip():
        result = await lesson.score(topic, turn.text)
        sid = _session(lesson, topic.id, "exam_answer", sessions)
        for s in result.ideas:
            if s.status != "missing" and sid is not None:
                lesson.progress.record_idea(sid, s.idea_id, s.status, s.evidence or None)
    _close(lesson, sessions)


__all__: list[Any] = ["run_mode", "doubt", "exercise", "revision", "exam_answer", "revision_order"]
