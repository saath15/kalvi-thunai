"""What a lesson needs from the outside world: a clock, an inbox of voice events, a voice."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any, Awaitable, Callable, Iterable, Optional, Protocol


class Inbox:
    """Events for the lesson: captions, VAD edges, barge-in, playback, client controls.

    A plain deque plus an asyncio.Event, so events read while the app was speaking can be put
    back at the front for the next listening turn.
    """

    def __init__(self) -> None:
        self._items: deque = deque()
        self._event: Optional[asyncio.Event] = None

    def _ev(self) -> asyncio.Event:
        if self._event is None:
            self._event = asyncio.Event()
        return self._event

    def put(self, item: dict) -> None:
        self._items.append(item)
        self._ev().set()

    def putback(self, items: Iterable[dict]) -> None:
        items = list(items)
        for item in reversed(items):
            self._items.appendleft(item)
        if items:
            self._ev().set()

    def get_nowait(self) -> Optional[dict]:
        if self._items:
            return self._items.popleft()
        self._ev().clear()
        return None

    def drain(self) -> list[dict]:
        out = list(self._items)
        self._items.clear()
        self._ev().clear()
        return out

    def __len__(self) -> int:
        return len(self._items)

    async def get(self, timeout: float) -> Optional[dict]:
        item = self.get_nowait()
        if item is not None:
            return item
        try:
            await asyncio.wait_for(self._ev().wait(), timeout)
        except asyncio.TimeoutError:
            return None
        return self.get_nowait()


class Clock(Protocol):
    def now(self) -> float: ...

    async def wait(self, inbox: Inbox, timeout: float) -> Optional[dict]: ...


class RealClock:
    def now(self) -> float:
        return time.monotonic()

    async def wait(self, inbox: Inbox, timeout: float) -> Optional[dict]:
        return await inbox.get(timeout)


class Voice(Protocol):
    """The voice session as the lesson drives it (app/brain/voice.py adapts VoiceSession)."""

    profile: dict

    async def say(self, phrase_id: str, values: Optional[dict] = None,
                  language: Optional[str] = None) -> Optional[str]: ...

    async def speak(self, text: str) -> Optional[str]: ...

    def speaking(self) -> bool: ...

    async def stop_speaking(self) -> None: ...

    async def listen(self, keyterms: list[str], mode: str = "answer") -> bool: ...

    async def unlisten(self) -> None: ...

    def set_mode(self, mode: str) -> None: ...

    async def emit(self, event: dict) -> None: ...

    def slower(self) -> None: ...

    def log(self, **fields: Any) -> None: ...


Runner = Callable[..., Awaitable[Any]]


async def thread_runner(fn: Callable, *args: Any, **kw: Any) -> Any:
    return await asyncio.to_thread(fn, *args, **kw)


async def inline_runner(fn: Callable, *args: Any, **kw: Any) -> Any:
    return fn(*args, **kw)
