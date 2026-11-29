"""Open conversation on the Sarvam path: every utterance gets a spoken reply, streamed, in the
student's language, and new words cancel what is being said. Fake speech and model; no network."""

import asyncio
import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from app.voice.session import VoiceSession
from app.voice.talk import FALLBACK, LIMIT_LINE, Talk, mix_of, take_sentences
from app.voice.tts import speech_language

from .fake_sarvam import KEY
from .helpers import sign_up

PROFILE = NS(id=1, display_name="Kavya Raman", klass=8, medium="english", talk_language="tanglish")


class FakeVoice:
    sample_rate, available = 24000, True

    def __init__(self, delay=0.0):
        self.said, self.delay = [], delay

    def is_cached(self, text):
        return False

    async def stream(self, sentence, allow_latin=False, language=None):
        self.said.append((sentence, language))
        await asyncio.sleep(self.delay)
        yield bytes(960)

    async def aclose(self):
        pass


class FakeTools:
    def __init__(self, passages=()):
        self.passages, self.queries = list(passages), []

    def recent_titles(self):
        return ["Force and Pressure"]

    def search_book(self, query):
        self.queries.append(query)
        return {"passages": self.passages}


def model(*replies, delay=0.0, seen=None):
    queue = list(replies)

    def stream(messages, **kw):
        if seen is not None:
            seen.append(messages)
        import time

        for piece in queue.pop(0):
            time.sleep(delay)
            yield "sarvam", piece

    return stream


def talk_rig(tmp_path, stream, **kw):
    sent = []

    async def send_json(m):
        sent.append(m)

    async def send_bytes(b):
        sent.append(b)

    settings = load_settings({"DATA_DIR": str(tmp_path), "LOG_DIR": str(tmp_path / "logs")})
    voice = FakeVoice()
    session = VoiceSession(send_json, send_bytes, settings, tts=None)
    session.tts = voice
    talk = Talk(session, settings, PROFILE, stream=stream, tools=kw.pop("tools", FakeTools()),
                merge_s=0.05, stable_s=kw.pop("stable_s", 0.05), **kw)
    talk.greeted = True  # the greeting has its own test
    return session, talk, voice, sent


async def settle(talk):
    for _ in range(200):
        await asyncio.sleep(0.02)
        if talk._reply is not None and talk._reply.done() and (talk._merge is None or talk._merge.done()):
            return
    raise AssertionError("no reply")


def lines(sent):
    return [m for m in sent if isinstance(m, dict) and m.get("type", "").startswith("tts")]


def test_sentences_are_cut_as_they_arrive():
    ready, rest = take_sentences("Aiyo! Pressure romba easy. Namma veetu")
    assert ready == ["Aiyo! Pressure romba easy."] and rest == "Namma veetu"
    assert take_sentences("no end yet") == ([], "no end yet")
    assert take_sentences("Oh! ") == ([], "Oh!")  # too short to speak alone
    opening = "Pressure is really just force on an area, so a sharp knife cuts"
    assert take_sentences(opening, opening=True) == (["Pressure is really just force on an area,"], "so a sharp knife cuts")
    assert take_sentences("Ready for it? then", opening=True) == (["Ready for it?"], "then")
    assert take_sentences("Yes, that is it. More", opening=True)[0] == ["Yes, that is it."]  # a short comma is not a cut
    assert take_sentences(opening) == ([], opening)


def test_language_follows_the_words():
    assert mix_of("அழுத்தம் என்றால் என்ன") == "Tamil"
    assert mix_of("pressure பத்தி சொல்லு ப்ளீஸ்").startswith("Tanglish")
    assert mix_of("what is pressure").startswith("English")
    assert speech_language("What is pressure?") == "en-IN"
    assert speech_language("Pressure ரொம்ப easy.") == "ta-IN"


def test_an_utterance_gets_a_spoken_reply_streamed_as_one_line(tmp_path):
    seen = []
    tools = FakeTools([{"page": 12, "class": 8, "text": "Pressure is force per unit area."}])

    async def run():
        session, talk, voice, sent = talk_rig(
            tmp_path, model(["Aiyo, pressure romba ", "easy. Area chinnadha irundha pressure adhigam. "], seen=seen),
            tools=tools)
        talk.start()
        session._notify({"type": "final", "text": "What is"})
        session._notify({"type": "final", "text": "pressure?"})  # merged into one turn
        await settle(talk)
        await talk.stop()
        await session.close()
        return talk, voice, sent

    talk, voice, sent = asyncio.run(run())
    assert [s for s, _ in voice.said] == ["Aiyo, pressure romba easy.", "Area chinnadha irundha pressure adhigam."]
    assert [lang for _, lang in voice.said] == ["en-IN", "en-IN"]
    kinds = [(m["type"], m["last"]) for m in lines(sent)]
    assert kinds == [("tts.start", False), ("tts.end", False), ("tts.start", False), ("tts.end", False),
                     ("tts.end", True)]
    assert len({m["id"] for m in lines(sent)}) == 1
    assert len(seen) == 1 and tools.queries == ["What is pressure?"]
    system, user = seen[0][0]["content"], seen[0][-1]["content"]
    assert "Kavya" in system and "Raman" not in system and "force per unit area" in user
    assert '<<<DATA name="textbook"' in user and user.rstrip().endswith("What is pressure?")
    assert [m["role"] for m in talk.history] == ["user", "assistant"]
    log = (tmp_path / "logs" / "sessions.jsonl").read_text(encoding="utf-8")
    turn = [json.loads(x) for x in log.splitlines() if '"talk_turn"' in x][0]
    assert turn["first_audio_ms"] is not None and "pressure" not in log.lower()


def test_new_words_cancel_the_reply_and_get_their_own(tmp_path):
    async def run():
        session, talk, voice, sent = talk_rig(
            tmp_path, model(["First answer is long. ", "It keeps going on. "] * 20, ["Second answer here. "],
                            delay=0.03))
        talk.start()
        session._notify({"type": "final", "text": "tell me about force"})
        await asyncio.sleep(0.25)
        await session.barge_in(None)  # the student starts talking
        session._notify({"type": "final", "text": "no, tell me about light"})
        await settle(talk)
        await talk.stop()
        await session.close()
        return voice

    voice = asyncio.run(run())
    said = [s for s, _ in voice.said]
    assert said[-1] == "Second answer here."
    assert len(said) < 15  # the long first answer was cut off


def test_the_apps_own_voice_is_not_answered(tmp_path):
    seen = []

    async def run():
        session, talk, _voice, _sent = talk_rig(tmp_path, model(["Should never be asked. "], seen=seen))
        talk.start()
        session.speaking_id = "s9"
        session.lines["s9"] = {"started": session.clock(), "audio_ms": 5000, "chars": 20, "failed": False}
        session._notify({"type": "final", "text": "an echo of the app"})
        await asyncio.sleep(0.2)
        await talk.stop()
        await session.close()

    asyncio.run(run())
    assert seen == []


def test_waiting_is_shown_not_spoken_and_failure_is_kind(tmp_path):
    from app.book import llm

    def broken(messages, **kw):
        import time

        time.sleep(0.2)
        raise llm.LLMUnavailable("sarvam HTTP 500: secret detail")
        yield  # pragma: no cover

    async def run():
        session, talk, voice, sent = talk_rig(tmp_path, broken)
        talk.start()
        session._notify({"type": "final", "text": "what is light"})
        await settle(talk)
        await talk.stop()
        await session.close()
        return voice, sent

    voice, sent = asyncio.run(run())
    assert {"type": "orb", "state": "thinking"} in sent
    captions = [m for m in sent if isinstance(m, dict) and m.get("kind") == "app"]
    assert [m["phrase"] for m in captions] == [None]  # only the reply itself was said: no "mm"
    assert len(voice.said) == 1
    assert voice.said[-1][0] == FALLBACK["tamil"]  # the chosen language (Tanglish), whatever was heard
    assert all("secret" not in str(m) for m in sent)


def test_a_settled_partial_gives_a_head_start_that_is_used_or_dropped(tmp_path):
    seen = []

    async def run(final):
        seen.clear()
        session, talk, voice, _sent = talk_rig(
            tmp_path / final[:3], model(["Early answer here. "], ["Late answer here. "], seen=seen), stable_s=0.05)
        talk.start()
        session._notify({"type": "partial", "text": "what is light"})
        await asyncio.sleep(0.25)  # unchanged long enough
        asked_early = len(seen)
        session._notify({"type": "final", "text": final})
        await settle(talk)
        await talk.stop()
        await session.close()
        return asked_early, [s for s, _ in voice.said]

    early, said = asyncio.run(run("What is light?"))
    assert early == 1 and said == ["Early answer here."] and len(seen) == 1  # one model call, started early
    early, said = asyncio.run(run("tell me a joke about school"))
    assert early == 1 and said == ["Late answer here."] and len(seen) == 2  # different words: asked again


def test_every_spoken_request_uses_the_same_voice(tmp_path, fake_sarvam):
    """The hello, fixed lines, lesson lines and replies: one model, one speaker."""
    settings = load_settings({"SARVAM_API_KEY": KEY, "SARVAM_BASE_URL": fake_sarvam.base_url,
                              "DATA_DIR": str(tmp_path), "LOG_DIR": str(tmp_path)})

    async def run():
        async def send(_m):
            pass

        session = VoiceSession(send, send, settings)
        talk = Talk(session, settings, PROFILE, stream=model(["Sure thing, listen. ", "ஒளி நேரா போகும். "]),
                    tools=FakeTools(), merge_s=0.05)
        talk.start()  # the hello
        await settle(talk)
        await session.say_phrase("flip")
        await session.wait_speaking()
        await session.speak("இது ஒரு பாடம்.")
        await session.wait_speaking()
        await talk.stop()
        await session.close()

    asyncio.run(run())
    bodies = [r["body"] for r in fake_sarvam.state.tts_requests]
    assert len(bodies) >= 4
    assert {(b["model"], b["speaker"]) for b in bodies} == {(settings.tts_model, settings.tts_speaker)}
    assert {b["language_code"] for b in bodies} == {"ta-IN", "en-IN"}


def test_only_passages_that_contain_what_was_asked_reach_the_chat():
    from app.voice.gemini_live import relevant

    limestone = {"text": "Lime stone is the raw material used to make cement and food grade lime."}
    leaves = {"text": "Photosynthesis is how a leaf makes food using sunlight."}
    words = {"content": ["photosynthesis", "leaf", "food", "make"], "mapped": []}
    assert relevant([limestone, leaves], words) == [leaves]
    assert relevant([limestone], words) == []
    assert relevant([leaves], {"content": ["am"], "mapped": []}) == []  # small talk gets no textbook
    tanglish = {"content": ["elai"], "mapped": [{"en": "leaf"}]}  # "elai" means leaf
    assert relevant([limestone, leaves], tanglish) == [leaves]


def test_the_reply_never_names_the_internal_text_block(tmp_path):
    async def run():
        session, talk, voice, _ = talk_rig(tmp_path, model(["The DATA says pressure is force on area. "]))
        talk.start()
        session._notify({"type": "final", "text": "what is pressure"})
        await settle(talk)
        await talk.stop()
        await session.close()
        return voice

    assert asyncio.run(run()).said[0][0] == "The book says pressure is force on area."


def test_repeated_identical_partials_still_give_the_head_start(tmp_path):
    seen = []

    async def run():
        session, talk, _voice, _ = talk_rig(tmp_path, model(["Here it is. "], seen=seen), stable_s=0.15)
        talk.start()
        for _ in range(8):  # the recogniser repeats the same words while it makes up its mind
            session._notify({"type": "partial", "text": "what is light"})
            await asyncio.sleep(0.05)
        asked = len(seen)
        await talk.stop()
        await session.close()
        return asked

    assert asyncio.run(run()) == 1


def test_the_daily_cap_stops_paid_replies(tmp_path):
    seen = []

    async def run():
        session, talk, voice, _ = talk_rig(tmp_path, model(["x"], seen=seen), allow=lambda: False)
        talk.start()
        session._notify({"type": "final", "text": "what is light"})
        await settle(talk)
        await talk.stop()
        await session.close()
        return voice

    voice = asyncio.run(run())
    assert seen == [] and " ".join(line for line, _ in voice.said) == LIMIT_LINE["tamil"]


def test_talk_mode_over_the_socket_greets_and_answers(tmp_path, fake_sarvam, monkeypatch):
    """The whole path as the browser uses it: sign in, start talking, speak, hear a reply."""
    from app.book import llm

    monkeypatch.setattr(llm, "SARVAM_BASE", fake_sarvam.base_url)
    monkeypatch.setattr(llm, "get_key", lambda name: KEY if name == "SARVAM_API_KEY" else None)
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm")
    app = create_app(load_settings({"SARVAM_API_KEY": KEY, "SARVAM_BASE_URL": fake_sarvam.base_url,
                                    "DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
                                    "DB_PATH": str(tmp_path / "app.db")}))
    with sign_up(TestClient(app)).websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "start", "mode": "talk"})
        spoken = []

        def until_reply_ends(count):
            ends = 0
            for _ in range(400):
                msg = ws.receive()
                if msg.get("bytes") is not None:
                    continue
                data = json.loads(msg["text"])
                if data.get("type") == "caption" and data.get("kind") == "app":
                    spoken.append(data["text"])
                if data.get("type") == "tts.end" and data.get("last"):
                    ends += 1
                    if ends == count:
                        return
            raise AssertionError("the app did not speak")

        until_reply_ends(2)  # the cached hello, then the personal greeting
        assert any("I am right here" in t for t in spoken)
        ws.send_json({"type": "playback", "event": "ended", "id": "s2"})
        spoken.clear()
        for _ in range(8):
            ws.send_bytes(b"\x01\x00" * 1600)  # speech
        for _ in range(3):
            ws.send_bytes(b"\x00" * 3200)  # then silence: the turn is over
        until_reply_ends(1)
        assert any("Tell me what you want to learn" in t for t in spoken)
    assert len(fake_sarvam.state.chat_requests) == 2
    query = fake_sarvam.state.stt_queries[-1]
    assert query["silence_duration_ms"] == "700"
