import json

import pytest

from app.config import ROOT
from app.voice.phrases import LATIN, TAMIL, PhrasesError, load_phrases
from app.voice.tts import check_line, split_sentences

PHRASES = ROOT / "data" / "phrases.json"

# Fixed lines the spec names (activity2 prompt, steps 0-7 and failure handling).
SPEC_IDS = {
    "ask_name", "ask_class", "confirm_profile", "greeting", "confirm_topic", "flip",
    "filler_mm", "filler_aprom", "thinking", "praise", "nice_try", "unsure_term", "finish",
    "noise", "silence_nudge", "distress",
}


@pytest.fixture(scope="module")
def phrases():
    return load_phrases(PHRASES)


def test_every_spec_line_is_present(phrases):
    assert SPEC_IDS <= set(phrases)


def test_lines_are_tamil_script_only(phrases):
    for p in phrases.values():
        fixed = p.ta
        for name in p.fields:
            fixed = fixed.replace("{" + name + "}", "")
        assert TAMIL.search(fixed), p.id
        assert not LATIN.search(fixed), p.id


def test_fixed_lines_pass_the_tts_check(phrases):
    for p in phrases.values():
        if not p.template:
            for sentence in split_sentences(p.ta):
                check_line(sentence)


def test_templates_fill_with_tamil_values(phrases):
    line = phrases["praise"].fill(idea="சூரிய வெளிச்சம்")
    assert line.startswith("சூரிய வெளிச்சம்-னு")
    with pytest.raises(PhrasesError):
        phrases["greeting"].fill()


def test_distress_line_keeps_the_helpline_number(phrases):
    assert "14416" in phrases["distress"].ta


def test_bad_files_are_rejected(tmp_path):
    bad = tmp_path / "p.json"
    for raw in (
        {"phrases": [{"id": "x", "ta": "hello"}]},
        {"phrases": [{"id": "x", "ta": "வணக்கம் {name}"}]},  # field without template flag
        {"phrases": [{"id": "x", "ta": "வணக்கம்"}, {"id": "x", "ta": "சரி"}]},
        {"nope": 1},
    ):
        bad.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(PhrasesError):
            load_phrases(bad)
