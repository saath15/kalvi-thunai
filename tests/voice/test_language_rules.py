"""One chosen language (default Latin-script Tanglish), third scripts never answered or shown, and
the friend's name kept apart from the student's."""

import asyncio
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app import provider
from app.config import load_settings
from app.main import create_app
from app.voice import languages
from app.voice.gemini_live import GeminiVoice
from app.voice.persona import system_instruction
from app.voice.tools import Tools

from tests.helpers import ORIGIN, sign_up


@pytest.fixture
def settings(tmp_path):
    return load_settings({"DB_PATH": str(tmp_path / "state" / "app.db"), "LOG_DIR": str(tmp_path / "logs"),
                          "GEMINI_API_KEY": "fake"})


def signed_up(settings):
    client = sign_up(TestClient(create_app(settings)))
    me = client.get("/api/me").json()
    me = me.get("profile") or me
    return client, me


def student(me, **extra):
    return NS(id=me["id"], klass=9, medium="english", display_name="Kavya Raman",
              **{"talk_language": "tanglish", "assistant_nickname": "", **extra})


@pytest.fixture
def gemini():
    provider.use_gemini(True)
    yield
    provider.use_gemini(False)


def test_the_default_is_tanglish_in_latin_letters_and_never_hindi(gemini):
    text = system_instruction(NS(display_name="Kavya", klass=9, medium="english", talk_language=""), [])
    assert "Reply ONLY in Tanglish written only in Latin letters" in text and "Never use any other language" in text
    tamil = system_instruction(NS(display_name="Kavya", klass=9, medium="tamil", talk_language="tamil"), [])
    assert "Reply ONLY in Tamil, in Tamil script" in tamil


def test_name_1_the_friend_and_the_student_are_told_apart():
    text = system_instruction(NS(display_name="Kavya Raman", klass=9, medium="english"), [])
    assert "Your name is Thunai; the student's name is Kavya. Never call the student Thunai" in text


def test_name_2_a_new_name_is_stored_for_this_student_only_for_the_friend(settings):
    client, me = signed_up(settings)
    tools = Tools(settings, student(me))
    assert tools.call("rename_assistant", {"name": "Sathvika"}) == {"ok": True, "saved": True,
                                                                   "your_name": "Sathvika"}
    after = client.get("/api/me").json()
    after = after.get("profile") or after
    assert after["assistant_name"] == "Sathvika" and after["display_name"] == me["display_name"]
    text = system_instruction(student(me, assistant_nickname="Sathvika"), [])
    assert "Your name is Sathvika; the student's name is Kavya. Never call the student Sathvika" in text


def test_name_3_the_friend_cannot_take_the_students_name_or_noise(settings):
    _client, me = signed_up(settings)
    tools = Tools(settings, student(me))
    assert tools.rename_assistant("kavya")["ok"] is False
    assert tools.rename_assistant("<script>")["ok"] is False
    assert tools.rename_assistant("x")["ok"] is False


def test_seven_talk_languages_can_be_saved_and_others_are_refused(settings):
    client, me = signed_up(settings)
    tools = Tools(settings, student(me))
    tools.heard_text = lambda: "Thunai, Tamil-la pesu please, then Hindi, then Telugu"
    assert tools.call("set_language", {"choice": "Tamil", "heard": "tamil-la pesu please"})["saved"] is True
    assert client.get("/api/me").json().get("talk_language") == "tamil"
    for choice in ("hindi", "telugu", "malayalam", "kannada"):
        tools.heard_text = lambda c=choice: f"Please speak {c}"
        assert tools.call("set_language", {"choice": choice, "heard": f"speak {choice}"})["saved"] is True
        assert client.get("/api/me").json()["talk_language"] == choice
    assert tools.call("set_language", {"choice": "french", "heard": "speak french"})["ok"] is False
    assert tools.call("set_language", {"choice": "tanglish", "heard": "speak french"})["ok"] is False  # not said
    conn = tools._db()
    try:
        row = conn.execute("SELECT talk_language, talk_extra FROM profiles WHERE id = ?", (me["id"],)).fetchone()
    finally:
        conn.close()
    assert (row[0], row[1]) == ("english", "kannada")  # the CHECKed column keeps one of its three values


def test_a_chosen_script_is_never_taken_for_a_mis_hearing_and_the_voice_speaks_it():
    assert languages.other_script("यूनिट एक") and not languages.other_script("यूनिट एक", {"hindi"})
    assert languages.other_script("యూనిట్ ఒకటి") and not languages.other_script("యూనిట్ ఒకటి", {"telugu"})
    assert languages.other_script("यूनिट एक", {"telugu"})  # only the chosen language's script
    assert [languages.voice_code(c) for c in ("hindi", "telugu", "malayalam", "kannada", "tamil", "english")] ==         ["hi-IN", "te-IN", "ml-IN", "kn-IN", "ta-IN", "en-IN"]


def test_signup_and_settings_accept_the_wider_set(settings):
    client, me = signed_up(settings)
    for choice in ("hindi", "kannada", "tanglish"):
        assert client.patch("/api/me", json={"talk_language": choice}, headers=ORIGIN).json()["talk_language"] == choice
    assert client.patch("/api/me", json={"talk_language": "french"}, headers=ORIGIN).status_code == 422


@pytest.mark.parametrize("choice,code", [("tanglish", "en-IN"), ("english", "en-IN"), ("tamil", "ta-IN"),
                                         ("", "en-IN")])
def test_every_language_keeps_the_one_voice(settings, choice, code):
    kid = NS(id=None, klass=9, medium="english", display_name="Kavya", talk_language=choice)
    voice = GeminiVoice(None, None, settings, kid, None)
    assert voice.config()["speech_config"].get("language_code") is None  # one voice for every language


def message(**content):
    base = dict(input_transcription=None, output_transcription=None, interrupted=False, model_turn=None,
                turn_complete=False)
    return NS(server_content=NS(**{**base, **content}), tool_call=None, usage_metadata=None)


def relay(settings, messages, hindi=False):
    sent, asked = [], []

    async def run():
        async def send(m):
            sent.append(m)

        kid = NS(id=None, klass=9, medium="english", display_name="Kavya", talk_language="tanglish")
        voice = GeminiVoice(send, send, settings, kid, None)
        voice.tools.hindi_ok = hindi

        class Live:
            async def send_realtime_input(self, **kw):
                asked.append(kw.get("text", ""))

        voice._session = Live()
        for m in messages:
            await voice._handle(m)

    asyncio.run(run())
    return sent, asked


def test_tamil_heard_as_hindi_is_never_shown_and_a_hindi_answer_is_stopped_and_redone(settings):
    sent, asked = relay(settings, [
        message(input_transcription=NS(text="हे हाइट नहीं की")),
        message(output_transcription=NS(text="अरे, मुझे माफ़ कीजिएगा")),
        message(output_transcription=NS(text="यूनिट एक से नौ तक")),
    ])
    shown = [m.get("text", "") for m in sent if isinstance(m, dict) and m.get("type") == "caption"]
    assert not any(languages.other_script(t) for t in shown)
    assert any(m.get("type") == "tts.stopped" for m in sent if isinstance(m, dict))
    assert len(asked) == 1 and "wrong language" in asked[0]  # corrected once, not in a loop


def test_hindi_is_allowed_after_they_asked_for_it(settings):
    sent, asked = relay(settings, [message(output_transcription=NS(text="ठीक है, चलिए"))], hindi=True)
    assert asked == [] and any(m.get("kind") == "app" for m in sent if isinstance(m, dict))


def test_script_check():
    assert languages.other_script("यूनिट एक") and languages.other_script("这是一个")
    assert not languages.other_script("Pressure-na force per area") and not languages.other_script("அழுத்தம் ஒரு விசை")
    assert not languages.other_script("ab 25 !!")
