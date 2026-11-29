"""A provider failure never shows the provider's words to the student."""

from app.voice.public_errors import public_message

RAW = '{"error":{"message":"No credits available.","code":"insufficient_quota_error","request_id":"x"}}'


def test_provider_status_and_text_are_replaced():
    for feature, code in (("tts", "http_402"), ("stt", "insufficient_quota_error"), ("tts", "http_429"),
                          ("llm", "error")):
        out = public_message({"type": "error", "feature": feature, "code": code, "detail": RAW, "fatal": True})
        assert out == {"type": "error", "feature": feature, "code": "voice_resting", "fatal": True}


def test_our_own_codes_and_other_messages_pass():
    own = {"type": "error", "feature": "tts", "code": "key_not_set", "detail": "key not set"}
    assert public_message(own) == {"type": "error", "feature": "tts", "code": "key_not_set"}  # words are the page's own
    assert public_message({"type": "stt.reconnecting", "detail": RAW}) == {"type": "stt.reconnecting"}
    assert public_message({"type": "error", "code": "bad_json", "detail": "text frames must be JSON"})         == {"type": "error", "code": "bad_json"}  # a protocol error never shows our own words
    assert public_message({"type": "caption", "text": "hi"}) == {"type": "caption", "text": "hi"}
