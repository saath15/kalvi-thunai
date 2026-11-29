"""The student's own choice of voice: used by the talk, the read-aloud and the opening line; one per talk."""

from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from app.voice import gemini_models
from app.voice.gemini_live import GeminiVoice
from app.voice.gemini_tts import GeminiTTS
from tests.helpers import sign_up

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def settings(tmp_path):
    return load_settings({"DB_PATH": str(tmp_path / "state" / "app.db"), "LOG_DIR": str(tmp_path / "logs"),
                          "GEMINI_API_KEY": "fake"})


def test_the_default_is_the_calm_voice_and_a_choice_holds_for_the_next_talk(settings, tmp_path):
    from google.genai import types

    client = sign_up(TestClient(create_app(settings)))
    me = client.get("/api/me").json()
    assert me["voice_name"] == "Charon" == gemini_models.VOICE
    kid = NS(id=me["id"], klass=9, medium="english", display_name="Kavya", talk_language="tanglish")

    async def nothing(*_a):
        pass

    def config(voice):
        return voice.config()

    talk = GeminiVoice(nothing, nothing, settings, kid, nothing)
    first = config(talk)
    types.LiveConnectConfig.model_validate(first)  # the library accepts every setting
    assert first["speech_config"] == {"voice_config": {"prebuilt_voice_config": {"voice_name": "Charon"}}}
    assert first["temperature"] == 0.7 and "anna" in first["system_instruction"]
    assert client.patch("/api/me", json={"voice_name": "Aoede"}, headers=ORIGIN).json()["voice_name"] == "Aoede"
    assert config(talk)["speech_config"] == first["speech_config"]  # never changes in the middle of a talk
    later = config(GeminiVoice(nothing, nothing, settings, kid, nothing))
    assert later["speech_config"]["voice_config"]["prebuilt_voice_config"]["voice_name"] == "Aoede"
    assert "akka" in later["system_instruction"]
    assert client.patch("/api/me", json={"voice_name": "Puck"}, headers=ORIGIN).status_code == 422


def test_each_voice_has_its_own_clips(tmp_path):
    a = GeminiTTS("k", cache_dir=tmp_path, voice="Charon")
    b = GeminiTTS("k", cache_dir=tmp_path, voice="Aoede")
    assert a.cache_key("Hi!", "m") != b.cache_key("Hi!", "m")
    assert GeminiTTS("k", cache_dir=tmp_path, voice="nonsense").voice == "Charon"
