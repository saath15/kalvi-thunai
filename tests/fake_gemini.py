"""In-process fakes of the Gemini Live client (google-genai aio.live.connect), no network.

    fake = FakeLive()                       # connect=fake.connect
    fake.refuse.add("gemini-3.8-live")      # that model will not open
    fake.reader = lambda text: [...]        # messages for one text turn (reading voice)
    fake.heard = ["Ila", "Ilai pachai"]     # transcription pieces after audio arrives (listening)
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS
from typing import Any, Callable, Optional


def audio_msg(data: bytes) -> NS:
    return NS(server_content=NS(model_turn=NS(parts=[NS(inline_data=NS(data=data))]),
                                output_transcription=None, input_transcription=None,
                                turn_complete=False, interrupted=False), tool_call=None, usage_metadata=None)


def said_msg(text: str) -> NS:
    return NS(server_content=NS(model_turn=None, output_transcription=NS(text=text), input_transcription=None,
                                turn_complete=False, interrupted=False), tool_call=None, usage_metadata=None)


def heard_msg(text: str, finished: bool = False) -> NS:
    return NS(server_content=NS(model_turn=None, output_transcription=None,
                                input_transcription=NS(text=text, finished=finished),
                                turn_complete=False, interrupted=False), tool_call=None, usage_metadata=None)


def done_msg() -> NS:
    return NS(server_content=NS(model_turn=None, output_transcription=None, input_transcription=None,
                                turn_complete=True, interrupted=False), tool_call=None, usage_metadata=None)


def read_back(text: str, *, chunks: int = 3, size: int = 4800) -> list:
    """What a reading voice sends for one line: its words, audio, turn complete."""
    return [said_msg(text)] + [audio_msg(bytes([1, 0]) * (size // 2)) for _ in range(chunks)] + [done_msg()]


class FakeSession:
    def __init__(self, owner: "FakeLive", model: str, config: dict) -> None:
        self.owner, self.model, self.config = owner, model, config
        self.queue: asyncio.Queue = asyncio.Queue()
        self.texts: list[str] = []
        self.audio = bytearray()
        self.closed = False
        self.activity: list[str] = []

    async def send_realtime_input(self, *, text: Optional[str] = None, audio: Any = None,
                                  activity_start: Any = None, activity_end: Any = None,
                                  audio_stream_end: Any = None) -> None:
        if self.closed:
            raise ConnectionError("closed")
        if activity_start is not None:
            self.activity.append("start")
        if activity_end is not None:
            self.activity.append("end")
        if audio_stream_end:
            self.activity.append("stream_end")
        if text is not None:
            self.texts.append(text)
            for m in self.owner.reader(text):
                self.queue.put_nowait(m)
        if audio is not None:
            data = audio["data"] if isinstance(audio, dict) else audio.data
            self.audio.extend(data)
            if self.owner.heard and len(self.audio) >= self.owner.heard_after:
                self.queue.put_nowait(heard_msg(self.owner.heard.pop(0)))
                self.audio.clear()

    async def send_client_content(self, **kw: Any) -> None:
        self.owner.client_content.append(kw)

    async def receive(self):
        while True:
            m = await self.queue.get()
            if m is None:
                raise ConnectionError("dropped")
            yield m
            sc = getattr(m, "server_content", None)
            if sc is not None and sc.turn_complete:
                return


class _Ctx:
    def __init__(self, owner: "FakeLive", model: str, config: dict) -> None:
        self.owner, self.model, self.config = owner, model, config
        self.session: Optional[FakeSession] = None

    async def __aenter__(self) -> FakeSession:
        if self.model in self.owner.refuse:
            raise RuntimeError("RESOURCE_EXHAUSTED quota secret-provider-words")
        self.session = FakeSession(self.owner, self.model, self.config)
        self.owner.sessions.append(self.session)
        return self.session

    async def __aexit__(self, *exc: Any) -> None:
        if self.session is not None:
            self.session.closed = True
            self.owner.closed += 1


class FakeLive:
    def __init__(self) -> None:
        self.refuse: set[str] = set()
        self.sessions: list[FakeSession] = []
        self.connects: list[tuple[str, dict]] = []
        self.closed = 0
        self.reader: Callable[[str], list] = read_back
        self.heard: list[str] = []
        self.heard_after = 3200
        self.client_content: list[dict] = []

    def connect(self, api_key: str, model: str, config: dict) -> _Ctx:
        assert api_key, "no key passed"
        self.connects.append((model, config))
        return _Ctx(self, model, config)
