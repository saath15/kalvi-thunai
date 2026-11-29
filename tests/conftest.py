import os
import subprocess
from pathlib import Path

os.environ["KT_WS_ALLOW_ANON"] = "1"  # older socket tests have no sign-in; tests/security unsets it
os.environ["KT_NO_WARMUP"] = "1"  # no background model loading while testing
os.environ["KT_NO_USAGE_LOG"] = "1"  # offline tests never write to the real logs/usage.jsonl
# No test may read the developer's real keys: not from the shell, not from the repository's .env.
os.environ["KT_DOTENV"] = os.path.join(os.path.dirname(__file__), "no-such.env")

import pytest
from fastapi.testclient import TestClient

from app.config import ROOT, load_settings
from app.main import create_app

from .fake_sarvam import FakeSarvam


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """The in-memory request windows are process-wide; each test starts with empty ones."""
    from app.security import wsguard
    from app.security.ratelimit import default_limiter

    default_limiter.reset()
    wsguard.reset()


@pytest.fixture(autouse=True)
def _no_real_keys(monkeypatch):
    """Tests must never see a real key from the developer's shell or .env file."""
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: False)
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def client(tmp_path):
    """The app exactly as it starts with no .env and no keys."""
    settings = load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs")})
    return TestClient(create_app(settings))


@pytest.fixture(scope="session")
def _fake_server():
    server = FakeSarvam().start()
    yield server
    server.stop()


@pytest.fixture
def fake_sarvam(_fake_server):
    """A local protocol fake of the Sarvam STT socket and TTS stream, fresh state per test."""
    _fake_server.state.reset()
    return _fake_server


def _env_file() -> Path:
    """The .env of the main checkout (worktrees have none of their own)."""
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=ROOT, capture_output=True, text=True, timeout=10, check=True,
        ).stdout.strip()
        main_env = Path(common).parent / ".env"
        if main_env.exists():
            return main_env
    except (OSError, subprocess.SubprocessError):
        pass
    return ROOT / ".env"


@pytest.fixture(scope="session")
def live_sarvam_key():
    """The real key for the few live tests. Read from .env, never printed or logged."""
    from dotenv import dotenv_values

    if os.environ.get("KT_LIVE") != "1":
        pytest.skip("live Sarvam tests spend credit: run them with KT_LIVE=1")
    path = _env_file()
    key = (dotenv_values(path).get("SARVAM_API_KEY") or "").strip() if path.exists() else ""
    if not key:
        pytest.skip("SARVAM_API_KEY is not set in .env: live Sarvam test skipped")
    return key


@pytest.fixture(scope="session")
def live_meter():
    """Live calls are metered into the main checkout's logs/usage.jsonl."""
    from app import usage

    return usage.UsageMeter(ROOT / "logs", usage.DEFAULT_BUDGET_INR, persist=True)


@pytest.fixture(autouse=True)
def _one_voice_starts_fresh():
    """The voice in use is shared by the whole process (app/voice/gemini_models.py)."""
    from app.voice import gemini_models

    gemini_models.reset()
    yield
    gemini_models.reset()
