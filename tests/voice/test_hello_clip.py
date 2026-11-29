"""The recorded hello over HTTP: signed in only, in the socket's voice, never a paid call."""

from fastapi.testclient import TestClient

from app.config import ROOT, load_settings
from app.main import create_app
from tests.helpers import sign_up


def app_for(tmp_path, **env):
    return create_app(load_settings({"DATA_DIR": str(ROOT / "data"), "DB_PATH": str(tmp_path / "app.db"),
                                     "LOG_DIR": str(tmp_path / "logs"), **env}))


def test_signed_out_gets_nothing(tmp_path):
    assert TestClient(app_for(tmp_path)).get("/api/clips/hello").status_code == 401


def test_the_committed_recording_plays_with_no_key(tmp_path):
    client = sign_up(TestClient(app_for(tmp_path)))
    got = client.get("/api/clips/hello")
    assert got.status_code == 200 and got.headers["content-type"] == "audio/wav"
    assert got.content[:4] == b"RIFF" and len(got.content) > 10000
    assert "max-age" in got.headers["cache-control"]


def test_other_lines_have_no_free_recording_and_unknown_names_are_refused(tmp_path):
    client = sign_up(TestClient(app_for(tmp_path)))
    assert client.get("/api/clips/practice").status_code == 204  # no committed recording, never a paid call
    assert client.get("/api/clips/lesson").status_code == 404  # there are no pre-made lessons
    assert client.get("/api/clips/..%2F..%2Fenv").status_code == 404
    assert client.get("/api/clips/anything").status_code == 404


def test_every_opening_line_renders_one_sentence_at_a_time():
    """The reading voice refuses more than one sentence per call: each clip must split cleanly."""
    from app.voice.clips_api import LINES
    from app.voice.tts import split_sentences

    for name, variants in LINES.items():
        for talk, line in variants.items():
            parts = split_sentences(line.format(name="Meena"))
            assert parts and all(len(split_sentences(p)) == 1 for p in parts), (name, talk)
