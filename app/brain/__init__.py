"""The teach-back brain: lesson state machine, scoring, gap loop, prerequisites and study modes.

    content.py     topic packs as the lesson sees them (ideas, story, terms, prerequisites)
    understand.py  LLM calls with typed results: reply interpretation, scoring, mini-stories
    terms.py       near spellings of idea terms (accents) and the "unsure" band
    distress.py    the distress word list check (data/distress.json)
    listen.py      turn timers as pure logic (teach turn, answers, noise)
    lesson.py      the lesson coroutine that drives a voice session
    modes.py       homework doubt, book exercise, exam-eve revision, exam answer
    voice.py       the adapter between a lesson and app/voice/session.py
"""
