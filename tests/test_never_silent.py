from app.voice.never_silent import PauseFiller, ThinkingFiller


def test_thinking_filler_within_one_second_then_repeats_every_four():
    f = ThinkingFiller()
    assert not f.poll(0.0)
    f.start(10.0)
    fired = [t for t in [10 + i / 10 for i in range(0, 130)] if f.poll(t)]
    assert fired[0] <= 11.0
    assert [round(t - 10, 1) for t in fired] == [0.6, 4.0, 8.0]  # capped at 3
    f.done()
    assert not f.active and not f.poll(30.0)


def test_pause_filler_waits_for_the_first_word():
    p = PauseFiller()
    assert p.poll(5.0) is None  # no word yet: silence before teaching is another rule


def test_pause_filler_after_two_seconds_and_at_most_once_per_ten():
    p = PauseFiller()
    p.speech_started(0.0)
    p.speech_ended(1.0)
    assert p.poll(2.9) is None
    assert p.poll(3.0) == "filler_mm"
    assert p.poll(3.5) is None  # one per pause
    p.speech_started(4.0)
    p.speech_ended(5.0)
    assert p.poll(8.0) is None  # pause is long enough, but under 10 s since the last filler
    assert p.poll(13.0) == "filler_aprom"


def test_playing_a_filler_does_not_reset_the_silence_timer():
    p = PauseFiller()
    p.speech_started(0.0)
    p.speech_ended(1.0)
    assert p.poll(3.0)
    assert p.silence_s(4.5) == 3.5


def test_speaking_means_no_silence():
    p = PauseFiller()
    p.speech_started(0.0)
    assert p.silence_s(10.0) == 0.0
    assert p.poll(10.0) is None
