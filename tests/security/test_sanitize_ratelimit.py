import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.security.ratelimit import SlidingWindowLimiter, rate_limit
from app.security.sanitize import clean_text, has_control_chars, reject_control, strip_pii


def test_clean_text_normalises_and_limits():
    assert clean_text("  a " + chr(0) + "b" + chr(0x200B) + "   c d  ") == "a b c d"  # control and zero-width removed
    assert clean_text("e" + chr(0x301)) == chr(0xE9)  # NFC: e plus a combining acute becomes one letter
    assert len(clean_text("x" * 900, 500)) == 500
    assert clean_text("a\r\n\r\n b", keep_newlines=True) == "a\n\nb"
    assert clean_text("இலை  உணவு") == "இலை உணவு"  # Tamil stays intact


def test_reject_control_characters():
    assert has_control_chars("a\u0007b") and has_control_chars("a‮b")  # bell, bidi override
    with pytest.raises(ValueError):
        reject_control("name\u0000")
    assert reject_control("கவின்\tok") == "கவின்\tok"  # a tab is fine


@pytest.mark.parametrize("text", [
    "call me on 9876543210 please", "my number is +91 98765 43210", "98765-43210 is mine",
    "0 98765 43210", "reach +1 (415) 555 0132 now",
])
def test_phone_numbers_are_removed(text):
    out = strip_pii(text)
    assert "[phone]" in out or "[number]" in out
    assert not any(ch.isdigit() for ch in out.replace("[", "").replace("]", "")), out


def test_emails_and_links_are_removed():
    out = strip_pii("mail kavya.s+school@example.co.in or see https://x.example/a?b=1 and www.y.example")
    assert out == "mail [email] or see [link] and [link]"


def test_ordinary_numbers_survive():
    for text in ("see page 42", "class 8 chapter 3", "1.5 litres in 2024", "அத்தியாயம் 12, பக்கம் 108"):
        assert strip_pii(text) == text


def test_sliding_window_allows_then_refuses_then_recovers():
    t = [0.0]
    lim = SlidingWindowLimiter(clock=lambda: t[0])
    assert [lim.hit("k", 3, 60)[0] for _ in range(3)] == [True, True, True]
    ok, retry = lim.hit("k", 3, 60)
    assert not ok and retry == pytest.approx(60)
    t[0] = 59
    assert lim.hit("k", 3, 60)[0] is False
    t[0] = 60.5  # the first hit has left the window
    assert lim.hit("k", 3, 60)[0] is True
    assert lim.hit("other", 3, 60)[0] is True  # keys are independent


def _app(limiter, limit=2):
    app = FastAPI()

    @app.get("/x", dependencies=[Depends(rate_limit("x", limit, 60, limiter))])
    def x() -> dict:
        return {"ok": True}

    return TestClient(app)


def test_route_dependency_returns_429_with_retry_after_per_caller():
    t = [100.0]
    client = _app(SlidingWindowLimiter(clock=lambda: t[0]))
    mine, other = {"kt_session": "token-a"}, {"kt_session": "token-b"}
    assert client.get("/x", cookies=mine).status_code == 200
    assert client.get("/x", cookies=mine).status_code == 200
    res = client.get("/x", cookies=mine)
    assert res.status_code == 429
    assert int(res.headers["retry-after"]) >= 1
    assert res.json()["detail"]["error"] == "rate_limited" and res.json()["detail"]["retry_after"] >= 1
    assert client.get("/x", cookies=other).status_code == 200  # another profile has its own budget
    t[0] += 61
    assert client.get("/x", cookies=mine).status_code == 200


def test_many_sessions_from_one_address_hit_the_ip_ceiling():
    client = _app(SlidingWindowLimiter(clock=lambda: 0.0), limit=1)  # ip ceiling is 3x the limit
    codes = [client.get("/x", cookies={"kt_session": f"s{i}"}).status_code for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]
