"""A local stand-in for the two Sarvam endpoints we use, speaking the documented protocol.

It carries no real speech or content: transcripts are protocol markers like "u0 p1" (utterance
0, partial 1). "Voiced" audio is any frame with a non-zero sample; all-zero frames are silence.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse

from app.voice.audio import pcm_to_wav

KEY = "test-key"


@dataclass
class FakeState:
    stt_connections: int = 0
    stt_queries: list = field(default_factory=list)
    stt_headers: list = field(default_factory=list)
    audio_frames: int = 0
    silent_frames: int = 0
    audio_bytes: int = 0
    got_end: int = 0
    drop_first_after: Optional[int] = None  # close the first connection after N audio frames
    tts_requests: list = field(default_factory=list)
    chat_requests: list = field(default_factory=list)
    tts_chunks: int = 4
    tts_chunk_bytes: int = 4801  # odd on purpose: the client must keep samples aligned
    tts_delay_s: float = 0.0
    tts_wav_header: bool = False
    tts_status: int = 200

    def reset(self) -> None:
        self.__init__()


def _fence(text: str, name: str) -> str:
    m = re.search(r'<<<DATA name="' + re.escape(name) + r'[^"]*" id=(\w+)>>>\n(.*?)\n<<<END DATA id=\1>>>', text, re.S)
    return m.group(2) if m else ""


def fake_exercise_reply(messages: list) -> Optional[str]:
    """KT_FAKE_EXERCISE=1 (page checks only): a canned exercise verdict that looks real. Option
    (c), or an answer with the first source's key word, is "right"; anything else "wrong". The
    evidence is copied from the first source, as a model must. None for every other request."""
    if os.environ.get("KT_FAKE_EXERCISE") != "1" or len(messages) < 2:
        return None
    system, user = str(messages[0].get("content", "")), str(messages[1].get("content", ""))
    if "EXERCISE CHECK" not in system:
        return None
    answer = _fence(user, "STUDENT ANSWER").lower()
    source = _fence(user, "SOURCE ")
    sid, _, text = source.partition("\n")
    sid = sid.replace("[source id:", "").strip(" ]")
    evidence = " ".join(text.split()[:10])
    right = answer.startswith("(c)")
    return json.dumps({
        "basis": "book" if evidence else "none", "verdict": "right" if right else "wrong",
        "right_option": "c", "answer_words": [], "evidence": evidence, "evidence_id": sid, "idea_id": sid,
        "why": "Book-la sonna maadhiri, idhu dhaan sari.",
        "hint": "Unit-la indha idea pathi irukkira page-a thirumba paaru.",
        "explanation": "Indha idea-va simple-aa paakalaam: book idha theliva solludhu.",
        "example": "Kadaiyila arisi vaangum podhu alavu paarkkira maadhiri yosichu paaru."})


def build_app(state: FakeState) -> FastAPI:
    app = FastAPI()

    @app.websocket("/speech-to-text-realtime/ws")
    async def stt(ws: WebSocket) -> None:
        state.stt_connections += 1
        conn = state.stt_connections
        state.stt_queries.append(dict(ws.query_params))
        state.stt_headers.append(dict(ws.headers))
        await ws.accept()
        if ws.headers.get("api-subscription-key") != KEY:
            await ws.send_json({"event": "error", "code": "invalid_subscription_key",
                                "is_fatal": True, "message": "bad key", "status_code": 401})
            await ws.close(code=1003)
            return
        await ws.send_json({"event": "session.begin", "request_id": f"r{conn}", "config": {}})
        utt, in_utt, parts, frames, voiced_bytes = 0, False, 0, 0, 0
        try:
            while True:
                msg = await ws.receive_json()
                event = msg.get("event")
                if event == "ping":
                    await ws.send_json({"event": "pong"})
                elif event == "end":
                    state.got_end += 1
                    if in_utt:
                        await ws.send_json({"event": "transcript.final", "utterance_idx": utt,
                                            "text": f"u{utt} final"})
                    await ws.send_json({"event": "session.end", "request_id": f"r{conn}",
                                        "audio_duration_s": voiced_bytes / 32000,
                                        "total_utterances": utt + int(in_utt)})
                    await ws.close()
                    return
                elif event == "audio_input":
                    pcm = base64.b64decode(msg["audio"])
                    frames += 1
                    state.audio_frames += 1
                    state.audio_bytes += len(pcm)
                    voiced = any(pcm)
                    if not voiced:
                        state.silent_frames += 1
                    voiced_bytes += len(pcm)
                    if voiced:
                        if not in_utt:
                            in_utt, parts = True, 0
                            await ws.send_json({"event": "vad.speech_start", "utterance_idx": utt,
                                                "confidence": 0.9})
                        parts += 1
                        await ws.send_json({"event": "transcript.partial", "utterance_idx": utt,
                                            "text": f"u{utt} p{parts}"})
                    elif in_utt:
                        await ws.send_json({"event": "vad.speech_end", "utterance_idx": utt,
                                            "confidence": 0.9})
                        await asyncio.sleep(0.02)
                        await ws.send_json({"event": "transcript.final", "utterance_idx": utt,
                                            "text": f"u{utt} final"})
                        in_utt = False
                        utt += 1
                    if conn == 1 and state.drop_first_after and frames >= state.drop_first_after:
                        await ws.close(code=1011)
                        return
        except WebSocketDisconnect:
            return

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        body = await request.json()
        state.chat_requests.append(body)

        async def sse():
            for piece in ("Sure, I am right here. ", "Tell me what you want to learn."):
                yield "data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}) + "\n\n"
            yield "data: [DONE]\n\n"

        if body.get("stream"):
            return StreamingResponse(sse(), media_type="text/event-stream")
        exercise = fake_exercise_reply(body.get("messages") or [])
        if exercise is not None:
            return JSONResponse({"choices": [{"message": {"content": exercise}}], "usage": {}})
        return JSONResponse({"choices": [{"message": {"content": "Sure."}}], "usage": {}})

    @app.post("/text-to-speech/stream")
    async def tts(request: Request):
        body = await request.json()
        state.tts_requests.append({"headers": dict(request.headers), "body": body})
        if request.headers.get("api-subscription-key") != KEY:
            return JSONResponse({"error": {"message": "invalid key"}}, status_code=403)
        if state.tts_status != 200:
            return JSONResponse({"error": {"message": "fake failure"}}, status_code=state.tts_status)
        rate = int(body.get("speech_sample_rate", 22050))
        pcm = bytes((i * 7) % 251 for i in range(state.tts_chunks * state.tts_chunk_bytes))
        if len(pcm) % 2:
            pcm = pcm[:-1]
        payload = pcm_to_wav(pcm, rate) if state.tts_wav_header else pcm

        async def gen():
            step = state.tts_chunk_bytes
            for i in range(0, len(payload), step):
                if state.tts_delay_s:
                    await asyncio.sleep(state.tts_delay_s)
                yield payload[i : i + step]

        return StreamingResponse(gen(), media_type="audio/pcm")

    return app


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeSarvam:
    def __init__(self) -> None:
        self.state = FakeState()
        self.port = free_port()
        config = uvicorn.Config(build_app(self.state), host="127.0.0.1", port=self.port,
                                log_level="warning", ws="websockets")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> "FakeSarvam":
        self.thread.start()
        deadline = time.time() + 10
        while not self.server.started:
            if time.time() > deadline:
                raise RuntimeError("fake Sarvam server did not start")
            time.sleep(0.02)
        return self

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=5)
