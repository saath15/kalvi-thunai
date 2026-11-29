from pathlib import Path

from app.config import Settings, load_settings


def test_loads_with_empty_environment():
    s = load_settings({})
    assert s.sarvam_api_key is None
    assert s.gemini_api_key is None
    assert s.keys == {"sarvam": False, "gemini": False}


def test_documented_defaults():
    s = load_settings({})
    assert s.stt_model == "saaras:v4"
    assert s.stt_mode == "codemix"
    assert s.language_code == "ta-IN"
    assert (s.tts_model, s.tts_speaker) == ("bulbul:v3", "ishita")
    assert s.llm_model == "sarvam-105b-conversations"
    assert s.sarvam_base_url == "https://api.sarvam.ai"
    assert s.port == 8000


def test_blank_values_count_as_not_set():
    s = load_settings({"SARVAM_API_KEY": "   ", "GEMINI_API_KEY": "", "STT_MODEL": " "})
    assert s.keys == {"sarvam": False, "gemini": False}
    assert s.stt_model == "saaras:v4"


def test_keys_are_hidden_from_repr():
    s = load_settings({"SARVAM_API_KEY": "secret-sarvam", "GEMINI_API_KEY": "secret-gemini"})
    assert s.keys == {"sarvam": True, "gemini": True}
    assert "secret" not in repr(s)
    assert "secret" not in str(s)


def test_overrides_are_read():
    s = load_settings({"STT_MODEL": "other", "PORT": "9001", "DATA_DIR": "somewhere"})
    assert s.stt_model == "other"
    assert s.port == 9001
    assert s.data_dir == Path("somewhere")


def test_bad_port_falls_back():
    assert load_settings({"PORT": "abc"}).port == 8000
    assert load_settings({"PORT": "70000"}).port == 8000


def test_demo_auto_follows_the_sarvam_key():
    assert load_settings({}).effective_demo() is True
    assert load_settings({"SARVAM_API_KEY": "k"}).effective_demo() is False


def test_demo_setting_beats_the_key():
    assert load_settings({"SARVAM_API_KEY": "k", "DEMO_MODE": "on"}).effective_demo() is True
    assert load_settings({"DEMO_MODE": "off"}).effective_demo() is False
    assert load_settings({"DEMO_MODE": "garbage"}).demo_mode == "auto"


def test_runtime_override_wins():
    s = load_settings({"DEMO_MODE": "on"})
    assert s.effective_demo(override=False) is False
    assert Settings().effective_demo(override=True) is True


def test_env_example_lists_every_variable():
    """Every variable the loader reads must appear in .env.example."""
    root = Path(__file__).resolve().parent.parent
    listed = {
        line.split("=", 1)[0].strip()
        for line in (root / ".env.example").read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    }
    source = (root / "app" / "config.py").read_text(encoding="utf-8")
    import re

    used = set(re.findall(r'get\("([A-Z_]+)"\)', source))
    assert used, "found no env variables in config.py"
    assert used <= listed, f"missing from .env.example: {sorted(used - listed)}"
