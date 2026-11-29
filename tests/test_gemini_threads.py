"""The provider decision reaches every thread that may call a model or a voice service."""

import asyncio
import contextvars
import threading
from concurrent.futures import ThreadPoolExecutor

from app import provider
from app.voice import talk


def _in_gate(fn):
    """Run fn in a fresh context where the gate said yes, as the socket handler does."""
    def run():
        provider.use_gemini(True)
        return fn()
    return contextvars.copy_context().run(run)


def test_plain_threads_lose_the_decision_and_start_thread_keeps_it():
    seen = {}

    def body():
        def look(name):
            seen[name] = provider.gemini_active()
        plain = threading.Thread(target=look, args=("plain",))
        plain.start(); plain.join()
        provider.start_thread(lambda: look("kept"), name="t").join()
        with ThreadPoolExecutor(1) as pool:
            seen["pool"] = pool.submit(provider.gemini_active).result()
            seen["pool_kept"] = provider.submit(pool, provider.gemini_active).result()

    _in_gate(body)
    assert seen == {"plain": False, "kept": True, "pool": False, "pool_kept": True}
    assert provider.gemini_active() is False  # nothing leaked into this context


def test_the_talk_stream_thread_sees_the_gate():
    seen = []

    def fake_stream(messages, **kw):
        seen.append(provider.gemini_active())
        yield "gemini", "hi"

    async def main():
        provider.use_gemini(True)
        pull = talk._Pull(fake_stream, [])
        assert await asyncio.wait_for(pull.queue.get(), 2) == "hi"
        assert await asyncio.wait_for(pull.queue.get(), 2) is None

    contextvars.copy_context().run(asyncio.run, main())
    assert seen == [True]


def test_the_history_summary_thread_sees_the_gate(tmp_path, monkeypatch):
    from app.history import memory

    seen = []
    done = threading.Event()
    real = provider.start_thread

    def watch(target, *, name):
        def wrapped():
            seen.append(provider.gemini_active())
            done.set()
        return real(wrapped, name=name)

    monkeypatch.setattr(provider, "start_thread", watch)
    mem = memory.TalkMemory.__new__(memory.TalkMemory)
    mem.session_id = 7
    _in_gate(lambda: mem.close())
    assert done.wait(2) and seen == [True]
