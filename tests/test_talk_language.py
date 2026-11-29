"""Language rules in talk mode: the chosen language (profile setting) is the only one; hearing
another changes nothing; an explicit request, read as a typed intent, changes and saves it; Settings
changes apply on the next turn; drift is corrected. Fake model and intent; no network."""

import asyncio
from types import SimpleNamespace as NS

from app import db
from app.brain.language import Intent, LanguageState, detect, matches

from .test_talk import FakeTools, model, settle, talk_rig

PROFILE = NS(id=1, display_name="Kavya Raman", klass=8, medium="english", talk_language="tamil")


def make_db(tmp_path, talk_language="tamil"):
    path = tmp_path / "state" / "app.db"
    db.migrate(path)
    c = db.connect(path)
    c.execute("INSERT INTO family (id, parent_pin_hash, created_at) VALUES (1, 'x', 't')")
    c.execute(
        "INSERT INTO profiles (id, family_id, display_name, username, credential_type, password_hash,"
        " class, school, board, medium, talk_language, avatar, parent_consent, consent_at, created_at,"
        " updated_at) VALUES (1, 1, 'p', 'p', 'pin', 'h', 8, 's', 'TN_STATE_BOARD', 'english', ?,"
        " 'leaf', 1, 't', 't', 't')", (talk_language,))
    c.commit()
    return c


def user_prompts(seen):
    return [m[-1]["content"] for m in seen]


def run_turns(tmp_path, texts, replies, intents=None):
    seen = []
    intents = intents or {}

    async def run():
        session, talk, voice, sent = talk_rig(tmp_path, model(*replies, seen=seen), tools=FakeTools(),
                                              intent=lambda t: intents.get(t, Intent(language=detect(t))))
        talk.profile = PROFILE
        talk.start()
        for step in texts:
            if callable(step):
                step()
                continue
            session._notify({"type": "final", "text": step})
            await settle(talk)
            await asyncio.sleep(0.6)  # past the end of the line, so the next words are heard
        await talk.stop()
        await session.close()
        return talk

    talk = asyncio.run(run())
    return talk, seen


def stored(conn):
    return conn.execute("SELECT talk_language FROM profiles WHERE id = 1").fetchone()[0]


def test_settings_change_applies_on_the_next_turn_without_reload(tmp_path):
    conn = make_db(tmp_path, "tamil")

    def switch():
        conn.execute("UPDATE profiles SET talk_language = 'english' WHERE id = 1")
        conn.commit()

    _talk, seen = run_turns(tmp_path, ["இலை என்ன பண்ணும்", switch, "இலை என்ன பண்ணும்", "இலை என்ன பண்ணும்"],
                            [["சரி, இலை சாப்பாடு செய்யும். "], ["Okay, a leaf makes food. "],
                             ["A leaf is the cook. "]])
    prompts = user_prompts(seen)
    assert "ONLY in Tamil, in Tamil script" in prompts[0]
    assert "ONLY in English only" in prompts[1] and "ONLY in English only" in prompts[2]  # it stays


def test_hearing_another_language_does_not_switch(tmp_path):
    make_db(tmp_path, "tamil")
    _talk, seen = run_turns(tmp_path, ["what is pressure", "pressure பத்தி சொல்லு", "अच्छा बताओ"],
                            [["அழுத்தம் ஒரு விசை. "], ["அழுத்தம் ன்னா force. "], ["அழுத்தம் ஒரு விசை. "]])
    assert all("ONLY in Tamil, in Tamil script" in p for p in user_prompts(seen))


def test_an_explicit_request_changes_it_saves_it_and_normal_returns_to_the_default(tmp_path):
    conn = make_db(tmp_path, "tamil")
    saved = []
    intents = {"english-la pesu": Intent(language="tanglish", pin="english"),
               "normal-a pesu": Intent(language="tanglish", pin="release")}
    _talk, seen = run_turns(
        tmp_path, ["english-la pesu", "இலை என்ன பண்ணும்", lambda: saved.append(stored(conn)),
                   "normal-a pesu", "இலை என்ன பண்ணும்"],
        [["Okay, English it is. "], ["A leaf makes food. "], ["Seri! "], ["Seri, leaf dhaan cook. "]], intents)
    p = user_prompts(seen)
    assert "ONLY in English only" in p[1] and saved == ["english"]
    assert "ONLY in Tanglish" in p[3] and stored(conn) == "tanglish"


def test_drift_correction_note_after_a_wrong_language_reply(tmp_path):
    make_db(tmp_path, "english")
    _talk, seen = run_turns(tmp_path, ["what is pressure", "and force"],
                            [["அழுத்தம் ஒரு விசை. "], ["Force is a push or pull. "]])
    assert "was not in English only" in user_prompts(seen)[1]


def test_language_state_unit():
    saved = []
    st = LanguageState(setting=lambda: saved[-1] if saved else "tanglish", save=saved.append)
    assert st.target() == "tanglish"
    st.heard("what is force")
    assert st.target() == "tanglish" and not saved
    st.heard("x", Intent(language="english", pin="english"))
    assert st.target() == "english" and st.phrase_language() == "english" and saved == ["english"]
    st.heard("x", Intent(language="english", pin="release"))
    assert st.target() == "tanglish" and saved[-1] == "tanglish"
    assert "Never use any other language" in st.instruction()
    assert matches("Force is a push.", "english") and not matches("விசை", "english")
    assert not matches("अच्छा, force एक धक्का है", "tanglish")


def test_pin_tag_from_the_reply_model_is_typed_and_never_spoken(tmp_path):
    seen = []

    async def run():
        session, talk, voice, sent = talk_rig(
            tmp_path, model(["<pin:english> Okay, English it is. "], ["A leaf makes food. "], seen=seen),
            tools=FakeTools())
        talk.profile = PROFILE
        talk.start()
        for text in ("english-la pesu", "இலை என்ன பண்ணும்"):
            session._notify({"type": "final", "text": text})
            await settle(talk)
            await asyncio.sleep(0.6)
        await talk.stop()
        await session.close()
        return voice

    voice = asyncio.run(run())
    spoken = [s for s, _ in voice.said]
    assert spoken[0] == "Okay, English it is." and not any("<pin" in s for s in spoken)
    assert "ONLY in English only" in user_prompts(seen)[1]
    assert "<pin:english>" in seen[0][0]["content"]  # the rule is in the system prompt
