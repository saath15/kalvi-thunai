"""Short opening lines over plain HTTP, so the page can play one the moment a button is tapped.

GET /api/clips/{name}   name: hello (Talk), lesson (before a story), practice (exercises, quiz).
                        A WAV in the student's language and in the voice the socket will use: the
                        Gemini reading voice behind the gate (rendered once, then cached; the hello
                        says the first name), otherwise the committed hello only. Never a paid
                        Sarvam call; 204 when there is no recording (so the page logs no error).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request, Response

from .. import provider
from ..auth import security as auth_security
from ..auth.errors import ApiError
from ..auth.store import Profile
from ..security.limits import profile_limit
from .audio import pcm_to_wav
from .phrases import load_phrases
from .session import phrases_path
from .tts import SarvamTTS, speech_language

log = logging.getLogger("kt.clips")
# Said by the Gemini voice. Tanglish is the default; {name} is the student's first name.
LINES = {
    "hello": {"tanglish": "Vanakkam {name}!", "english": "Hi {name}!", "tamil": "வணக்கம் {name}!"},
    "lesson": {"tanglish": "Seri, oru kadhai solren!", "english": "Okay, here comes a story!",
               "tamil": "சரி, ஒரு கதை சொல்றேன்!"},
    "practice": {"tanglish": "Seri, paakkalaam!", "english": "Okay, let us see!", "tamil": "சரி, பாக்கலாம்!"},
}
router = APIRouter(dependencies=[Depends(auth_security.check_origin)])


def _first_name(profile: Profile) -> str:
    word = (profile.display_name or "").split()[:1]
    clean = "".join(ch for ch in (word[0] if word else "") if ch.isalpha() or "஀" <= ch <= "௿")
    return clean[:20]


@router.get("/api/clips/{name}")
async def clip(name: str, request: Request,
               profile: Profile = Depends(profile_limit("clips", 40))) -> Response:
    settings = request.app.state.settings
    if name not in LINES:
        raise ApiError(404, "not_found", "No recording.")
    gemini = provider.gemini_active() and bool(settings.gemini_api_key)
    language = profile.talk_language if profile.talk_language in LINES[name] \
        else ("english" if profile.talk_language in ("hindi", "telugu", "malayalam", "kannada") else "tanglish")
    pcm = bytearray()
    try:
        if gemini:
            from .gemini_tts import GeminiTTS

            text = LINES[name][language].format(name=_first_name(profile)).replace(" !", "!")
            voice = GeminiTTS(settings.gemini_api_key, cache_dir=settings.data_dir / "cache" / "tts",
                              static_dir=settings.data_dir / "clips", log_dir=settings.log_dir)
            try:
                async for chunk in voice.stream(text, allow_latin=True):
                    pcm.extend(chunk)
            finally:
                await voice.aclose()
            rate = voice.sample_rate
        else:
            phrase = load_phrases(phrases_path(settings)).get("hello") if name == "hello" else None
            if phrase is None:
                return Response(status_code=204)
            text = (phrase.en or phrase.ta) if language == "english" else phrase.ta
            voice = SarvamTTS(None, cache_dir=settings.data_dir / "cache" / "tts",
                              static_dir=settings.data_dir / "clips", model=settings.tts_model,
                              speaker=settings.tts_speaker, language_code=settings.language_code)
            async for chunk in voice.stream(text, allow_latin=True, language=speech_language(text)):
                pcm.extend(chunk)
            rate = voice.sample_rate
    except Exception as exc:  # noqa: BLE001 - a missing opening line is never an error to the student
        log.warning("%s clip unavailable: %s", name, type(exc).__name__)
        return Response(status_code=204)
    return Response(bytes(pcm_to_wav(bytes(pcm), rate)), media_type="audio/wav",
                    headers={"Cache-Control": "private, max-age=86400"})
