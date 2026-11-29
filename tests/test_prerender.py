from app.config import load_settings
from app.voice import prerender
from app.voice.phrases import load_phrases
from app.voice.session import default_tts, phrases_path

from .fake_sarvam import KEY


def _use(monkeypatch, env):
    monkeypatch.setattr(prerender, "load_settings", lambda **_: load_settings(env))


def test_no_key_exits_cleanly_with_key_not_set(monkeypatch, tmp_path, capsys):
    _use(monkeypatch, {"DATA_DIR": str(tmp_path)})
    assert prerender.main([]) == 0
    out = capsys.readouterr().out
    assert "key not set" in out
    assert not (tmp_path / "cache").exists()


def test_dry_run_counts_fixed_sentences_and_skips_templates(monkeypatch, tmp_path, capsys):
    _use(monkeypatch, {"DATA_DIR": str(tmp_path)})
    assert prerender.main(["--dry-run"]) == 0
    assert "template(s) skipped" in capsys.readouterr().out


def test_renders_every_fixed_sentence_once(monkeypatch, tmp_path, fake_sarvam):
    env = {"SARVAM_API_KEY": KEY, "SARVAM_BASE_URL": fake_sarvam.base_url, "DATA_DIR": str(tmp_path)}
    _use(monkeypatch, env)
    assert prerender.main([]) == 0
    settings = load_settings(env)
    phrases = load_phrases(phrases_path(settings))
    tts = default_tts(settings)
    from app.voice.tts import split_sentences

    wanted = [s for p in phrases.values() if not p.template for s in split_sentences(p.ta)]
    assert all(tts.is_cached(s) for s in wanted)
    assert len(fake_sarvam.state.tts_requests) == len(wanted)
    assert prerender.main([]) == 0  # second run: everything cached, no calls
    assert len(fake_sarvam.state.tts_requests) == len(wanted)


def test_gemini_voice_renders_only_with_the_owner_switch(monkeypatch, tmp_path, capsys):
    from app.voice import gemini_tts

    from .fake_gemini import FakeLive

    fake = FakeLive()
    monkeypatch.setattr(gemini_tts, "_connect", fake.connect)
    env = {"GEMINI_API_KEY": "fake", "DATA_DIR": str(tmp_path), "LOG_DIR": str(tmp_path / "logs")}
    _use(monkeypatch, env)
    monkeypatch.delenv("KT_GEMINI_ADULT_TEST", raising=False)
    assert prerender.main(["--gemini"]) == 0
    assert "Nothing rendered" in capsys.readouterr().out and not fake.connects
    monkeypatch.setenv("KT_GEMINI_ADULT_TEST", "1")
    assert prerender.main(["--gemini"]) == 0
    phrases = load_phrases(phrases_path(load_settings(env)))
    from app.voice.tts import split_sentences

    wanted = [s for p in phrases.values() if not p.template for s in split_sentences(p.ta)]
    read = [t for s in fake.sessions for t in s.texts]
    assert sorted(read) == sorted(set(wanted)) and len(fake.connects) == 1
    assert len(list((tmp_path / "clips").glob("*.wav"))) == len(set(wanted))
    assert prerender.main(["--gemini"]) == 0  # second run: all cached, no new reading
    assert [t for s in fake.sessions for t in s.texts] == read
