"""The test run itself cannot reach a real key, so no failure message can print one."""

from app.book import keys, llm
from app.config import load_settings


def test_no_real_key_is_reachable_from_a_test():
    assert keys.get_key("SARVAM_API_KEY") is None and keys.get_key("GEMINI_API_KEY") is None
    assert load_settings(load_dotenv_file=True).keys == {"sarvam": False, "gemini": False}
    assert llm.providers() == []
