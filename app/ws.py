"""WebSocket endpoint for the browser voice loop (/ws). Message shapes: docs/ws-protocol.md.

Binary frames from the browser are 16 kHz mono 16-bit PCM from the mic. Binary frames to the
browser are TTS audio, framed by tts.start / tts.end JSON messages. With no SARVAM_API_KEY the
socket still works: voice features answer with an error whose code is "key_not_set".
Sign-in, origin and limits: app/security/wsguard.py.
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
from typing import Callable, Optional

from fastapi import WebSocket, WebSocketDisconnect

from . import db
from .config import Settings
from .security.limits import reading_charge, take_daily
from .telemetry import log_turn
from .voice.session import VoiceSession
from .brain.host import LessonHost
from .security import wsguard
from . import provider
from .voice import screen as screen_mod
from .voice import gemini_live
from .voice.public_errors import public_message
from .voice.talk import SILENCE_MS as TALK_SILENCE_MS, Talk

# The vendored VAD loads a WASM file and an ES module; some hosts lack these MIME types.
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("text/javascript", ".mjs")

PHASE = "P2-voice"
SessionFactory = Callable[..., VoiceSession]


async def handle_audio_socket(
    ws: WebSocket,
    settings: Settings,
    demo_mode: Callable[[], bool],
    *,
    session_factory: Optional[SessionFactory] = None,
) -> None:
    client_host = ws.client.host if ws.client else "unknown"
    guard, refused = wsguard.admit(ws.headers, ws.cookies, client_host, settings)
    if guard is None:
        await ws.close(code=refused)  # before accept: the browser sees a refused handshake
        return
    await ws.accept()
    lock = asyncio.Lock()
    open_ = True

    closed_because = "client_closed"

    async def close_with(code: int, reason: str) -> None:
        nonlocal open_, closed_because
        closed_because = reason
        await send_json({"type": "error", "code": reason, "fatal": True})
        open_ = False
        try:
            async with lock:
                await ws.close(code=code)
        except Exception:  # noqa: BLE001 - already closed
            pass

    async def send_json(payload: dict) -> None:
        nonlocal open_
        if not open_:
            return
        payload = public_message(payload)  # a provider's own error text never reaches the page
        try:
            async with lock:
                await ws.send_text(json.dumps(payload, ensure_ascii=False))
        except Exception:
            open_ = False

    async def send_bytes(data: bytes) -> None:
        nonlocal open_
        if not open_:
            return
        try:
            async with lock:
                await ws.send_bytes(data)
        except Exception:
            open_ = False

    # Gemini only behind the gate in app/provider.py; it holds for everything this socket starts,
    # so it is decided before the voice session picks its speech services.
    allowed = provider.gemini_allowed(ws.headers, client_host, ws.cookies, settings)
    provider.use_gemini(allowed)
    factory = session_factory or VoiceSession
    session = factory(send_json, send_bytes, settings)
    if getattr(session, "gemini", False) and hasattr(session.tts, "charge"):
        session.tts.charge = reading_charge(settings, guard.student)  # daily caps on reading aloud
    await send_json(
        {
            "type": "hello",
            "phase": PHASE,
            "demo_mode": demo_mode(),
            "keys": settings.keys,  # booleans only, never key values
            "voice": session.capabilities(),
        }
    )
    session.warm()
    gemini_ok = guard.student is not None and allowed
    live: Optional[gemini_live.GeminiVoice] = None
    start_request: dict = {}

    talk: Optional[Talk] = None

    def allow_reply() -> bool:  # the same daily cap as every other paid AI answer
        if guard.student is None:
            return False
        conn = db.connect(settings.db_file)
        try:
            return take_daily(conn, "ai", f"p{guard.student.id}", settings.daily_ai_calls)
        finally:
            conn.close()

    async def start_talk(terms: list) -> None:
        """Open conversation on the Sarvam path: listen, think, answer out loud."""
        nonlocal talk
        session.silence_ms = TALK_SILENCE_MS
        if talk is None:
            talk = Talk(session, settings, guard.student, allow=allow_reply)  # speaks in the session's voice
        talk.heard_hello = start_request.get("heard_hello", False)
        talk.start()  # Thunai says hello while speech recognition is still connecting
        if not await session.start_listening(terms, "answer"):
            await talk.stop()

    async def end_talk() -> None:
        session.silence_ms = None
        if talk is not None:
            await talk.stop()

    async def end_live() -> None:
        nonlocal live
        voice, live = live, None
        if voice is not None:
            await voice.close()

    async def live_lost(_reason: str) -> None:
        """Mid-conversation failure: carry on with the Sarvam path, and say so on screen."""
        nonlocal live, gemini_ok
        live, gemini_ok = None, False
        await send_json({"type": "notice", "code": "backup_voice"})
        await start_talk(start_request.get("keyterms", []))
    # Lessons (app/brain): the signed-in student, if any, comes from the session cookie.
    lessons = LessonHost(session, settings, student=guard.student)
    await guard.register(lambda: close_with(wsguard.REPLACED, "replaced"))
    frames = 0
    received = 0
    try:
        while True:
            wait_s, on_timeout = guard.time_left()
            try:
                message = await asyncio.wait_for(ws.receive(), timeout=wait_s)
            except asyncio.TimeoutError:
                await close_with(on_timeout, wsguard.REASONS[on_timeout])
                return
            if message["type"] == "websocket.disconnect" or not open_:
                return
            violation = guard.check(message)
            if violation is not None:
                await close_with(violation, wsguard.REASONS[violation])
                return
            if message.get("bytes") is not None:
                frames += 1
                received += len(message["bytes"])
                if (session.stt is not None or live is not None) and not guard.charge_speech(len(message["bytes"])):
                    await end_live()
                    await session.stop_listening()
                    await send_json({"type": "error", "feature": "stt", "code": guard.refusal, "fatal": True})
                    continue
                if live is not None:
                    await live.send_audio(message["bytes"])
                else:
                    await session.handle_audio(message["bytes"])
                continue
            text = message.get("text")
            if text is None:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                await send_json({"type": "error", "code": "bad_json", "detail": "text frames must be JSON"})
                continue
            if not isinstance(payload, dict):
                payload = {}
            kind = payload.get("type")
            if not guard.allows(kind, payload):
                await send_json({"type": "error", "code": "sign_in_required"})
                continue
            if kind in ("start", "say") or (isinstance(kind, str) and kind.startswith("lesson.")):
                if not guard.still_signed_in():  # logged out since the socket opened
                    await close_with(wsguard.NOT_SIGNED_IN, "sign_in_required")
                    return
            if kind == "ping":
                await send_json({"type": "pong"})
            elif kind == "profile":
                await send_json({"type": "profile", "profile": session.set_profile(payload.get("profile"))})
            elif kind == "start":
                if "profile" in payload:
                    session.set_profile(payload.get("profile"))
                terms = payload.get("keyterms")
                terms = [t for t in terms if isinstance(t, str)] if isinstance(terms, list) else []
                mode = str(payload.get("mode") or "answer")
                start_request.update(keyterms=terms, mode=mode, heard_hello=payload.get("heard_hello") is True)
                if live is not None and live.closed:
                    live = None  # the last conversation ended (goodbye): this is a fresh start
                if live is not None:
                    await send_json({"type": "stt.ready", "reconnected": False})
                    continue
                if gemini_ok and mode == "talk":
                    voice = gemini_live.GeminiVoice(send_json, send_bytes, settings, guard.student, live_lost)
                    voice.heard_hello = start_request.get("heard_hello", False)
                    voice.tools.screen = start_request.get("screen") or {}
                    if await voice.start():
                        live = voice
                        await send_json({"type": "notice", "code": "gemini_test_voice"})
                        await send_json({"type": "stt.ready", "reconnected": False})
                        continue
                    gemini_ok = False
                    await send_json({"type": "notice", "code": "backup_voice"})
                if mode == "talk" and guard.student is not None and not lessons.running:
                    await start_talk(terms)
                    continue
                await end_talk()
                await session.start_listening(terms, "answer" if mode == "talk" else mode)
            elif kind == "stop":
                await end_talk()
                await end_live()
                await session.stop_listening()
                await send_json({"type": "stats", "frames": frames, "bytes": received})
                frames = received = 0
            elif kind == "mode":
                session.set_mode(str(payload.get("mode") or "answer"))
            elif kind == "vad":
                session.client_vad(str(payload.get("event") or ""))
            elif kind == "say":
                values = payload.get("values") if isinstance(payload.get("values"), dict) else None
                await session.say_phrase(str(payload.get("phrase") or ""), values)
            elif kind == "screen":
                screen_now = screen_mod.clean(payload)
                if live is not None and not live.closed:
                    await live.set_screen(screen_now)
                start_request["screen"] = screen_now
            elif kind == "barge_in":
                stop_ms = payload.get("stop_ms")
                if live is not None:
                    live.interrupt()
                await session.barge_in(stop_ms if isinstance(stop_ms, (int, float)) else None)
            elif kind == "playback":
                session.playback(str(payload.get("event") or ""), payload.get("id"))
            elif isinstance(kind, str) and kind.startswith("lesson."):
                await end_talk()
                await end_live()  # lessons use the session's voice (Gemini reading voice when gated)
                await lessons.handle(kind[len("lesson."):], payload)
            else:
                await send_json(
                    {"type": "error", "code": "unknown_type", "detail": f"unknown message type: {kind!r}"}
                )
    except WebSocketDisconnect:
        return
    finally:
        open_ = False
        guard.release()
        await end_talk()
        await end_live()
        await lessons.close()  # cancels the lesson task
        await session.close()  # cancels speech, transcription and fillers: nothing more is spent
        try:
            log_turn(settings.log_dir, event="session_closed", reason=closed_because)
        except OSError:
            pass
