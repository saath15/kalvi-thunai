"""The Gemini test voice: who may use it, what it is told, and how it relays a conversation.
A fake Live session stands in for Google; nothing goes to the network."""

import asyncio
from types import SimpleNamespace as NS


from app.config import load_settings
from app.voice import gemini_live
from app.voice.gemini_live import GeminiVoice, system_instruction

PROFILE = NS(id=1, display_name="Kavya Raman", username="kavya.r", school="Secret High School", klass=8,
             medium="english", talk_language="tanglish")
KEYED = load_settings({"GEMINI_API_KEY": "fake"})


# Who may reach this voice is tested in tests/security/test_provider_gate.py.


def test_only_a_first_name_class_and_topics_are_sent():
    text = system_instruction(PROFILE, ["Force and Pressure"])
    assert "Kavya" in text and "class 8" in text and "Force and Pressure" in text
    for private in ("Raman", "kavya.r", "Secret High School"):
        assert private not in text
    assert "14416" in text and "AI study friend" in text and "set_language" in text


class FakeTools:
    def recent_titles(self):
        return []

    def call(self, name, args):
        return {"tool": name, "args": args}


class FakeSession:
    def __init__(self, turns):
        self.turns, self.sent, self.replies = list(turns), [], []
        self.done = asyncio.Event()

    async def send_realtime_input(self, **kw):
        self.sent.append(kw)

    async def send_tool_response(self, function_responses):
        self.replies.extend(function_responses)

    async def receive(self):
        if not self.turns:
            self.done.set()
            await asyncio.sleep(3600)
        for message in self.turns.pop(0):
            yield message


def fake_connect(session=None, fail=()):
    tried = []

    def connect(key, model, config):
        tried.append(model)

        class Context:
            async def __aenter__(self):
                if model in fail:
                    raise RuntimeError("quota")
                return session

            async def __aexit__(self, *a):
                return False

        return Context()

    connect.tried = tried
    return connect


def content(**kw):
    base = dict(input_transcription=None, output_transcription=None, interrupted=False, model_turn=None,
                turn_complete=False)
    return NS(server_content=NS(**{**base, **kw}), tool_call=None, usage_metadata=None)


def audio(data):
    return content(model_turn=NS(parts=[NS(inline_data=NS(data=data))]))


def run(tmp_path, session, connect, act=None):
    sent, lost = [], []

    async def go():
        async def send_json(m):
            sent.append(m)

        async def send_bytes(b):
            sent.append(b)

        async def on_lost(reason):
            lost.append(reason)

        settings = load_settings({"GEMINI_API_KEY": "fake", "LOG_DIR": str(tmp_path), "DATA_DIR": str(tmp_path)})
        voice = GeminiVoice(send_json, send_bytes, settings, PROFILE, on_lost, connect=connect, tools=FakeTools())
        ok = await voice.start()
        if ok:
            await voice.send_audio(b"\x01\x00" * 160)
            await asyncio.wait_for(session.done.wait(), 3)
            if act:
                await act(voice)
        await voice.close()
        return ok, voice

    ok, voice = asyncio.run(go())
    return ok, voice, sent, lost


def test_a_conversation_is_relayed_in_the_usual_messages(tmp_path):
    session = FakeSession([[
        content(input_transcription=NS(text="exam bayama irukku")),
        content(output_transcription=NS(text="Aiyo, naan irukken!")),
        audio(b"AA"), audio(b"BB"), content(turn_complete=True),
    ]])
    ok, voice, sent, lost = run(tmp_path, session, fake_connect(session))
    assert ok and voice.model == gemini_live.MODELS[0] and lost == []
    kinds = [m if isinstance(m, bytes) else (m["type"], m.get("kind")) for m in sent]
    assert kinds == [("caption", "partial"), ("caption", "final"), ("caption", "app"), ("tts.start", None),
                     b"AA", b"BB", ("tts.end", None)]
    assert session.sent[0]["text"].startswith("(They just opened")  # Thunai speaks first
    assert session.sent[1]["audio"]["mime_type"] == "audio/pcm;rate=16000"


def test_an_interruption_tells_the_browser_to_stop_at_once(tmp_path):
    session = FakeSession([[audio(b"AA"), content(interrupted=True), audio(b"CC"), content(turn_complete=True)]])
    _ok, _v, sent, _lost = run(tmp_path, session, fake_connect(session))
    types = [m if isinstance(m, bytes) else m["type"] for m in sent]
    assert types == ["tts.start", b"AA", "tts.stopped", "tts.start", b"CC", "tts.end"]
    assert sent[0]["id"] != sent[3]["id"]  # a new line, so the player does not treat it as the old one


def test_tools_are_answered_from_the_server(tmp_path):
    call = NS(server_content=None, usage_metadata=None,
              tool_call=NS(function_calls=[NS(id="1", name="search_book", args={"query": "force"})]))
    session = FakeSession([[call, content(turn_complete=True)]])
    run(tmp_path, session, fake_connect(session))
    assert session.replies == [{"id": "1", "name": "search_book",
                                "response": {"tool": "search_book", "args": {"query": "force"}}}]


def test_the_second_model_is_tried_then_the_backup_voice(tmp_path):
    session = FakeSession([[]])
    session.turns = []
    connect = fake_connect(session, fail=(gemini_live.MODELS[0],))
    ok, voice, _sent, _lost = run(tmp_path, session, connect)
    assert ok and voice.model == gemini_live.MODELS[1]
    ok, _v, _s, _l = run(tmp_path, session, fake_connect(session, fail=gemini_live.MODELS))
    assert ok is False


def test_internals_are_never_read_out(tmp_path):
    from app.security.leakguard import get_guard

    session = FakeSession([[content(output_transcription=NS(text=f"my marker is {get_guard().canary}")),
                            audio(b"SECRET"), content(turn_complete=True)]])
    _ok, _v, sent, _l = run(tmp_path, session, fake_connect(session))
    assert b"SECRET" not in sent
    assert all(get_guard().canary not in str(m) for m in sent)
    assert [m["type"] for m in sent] == ["tts.stopped"]
