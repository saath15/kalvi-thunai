import pytest


@pytest.fixture(autouse=True)
def _no_dotenv_keys(monkeypatch):
    """Book tests never read provider keys from any .env file."""
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    monkeypatch.delenv("KT_DOTENV", raising=False)
