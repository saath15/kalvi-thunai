"""Small PCM / WAV helpers. All audio here is mono signed 16-bit little-endian PCM."""

from __future__ import annotations

import io
import struct
import wave
from pathlib import Path


def pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


def read_wav(path: Path) -> tuple[bytes, int]:
    """Return (pcm, sample_rate) of a mono 16-bit WAV file."""
    with wave.open(str(path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path.name}: expected mono 16-bit PCM")
        return w.readframes(w.getnframes()), w.getframerate()


def wav_data_offset(head: bytes) -> int | None:
    """If `head` starts a RIFF/WAVE stream, return where the PCM in the data chunk begins.

    Returns None when `head` is not a WAV header, and -1 when more bytes are needed.
    """
    if not head.startswith(b"RIFF"):
        return None if len(head) >= 4 else -1
    pos = 12
    while True:
        if len(head) < pos + 8:
            return -1
        chunk_id = head[pos : pos + 4]
        (size,) = struct.unpack("<I", head[pos + 4 : pos + 8])
        if chunk_id == b"data":
            return pos + 8
        pos += 8 + size + (size & 1)


def silence(ms: int, sample_rate: int = 16000) -> bytes:
    return b"\x00\x00" * (sample_rate * ms // 1000)
