"""Distress words lead to the helpline, in Tamil, Tanglish and English."""

from app.brain.distress import is_distress


def test_distress_list_covers_tamil_tanglish_and_english():
    assert is_distress("enakku vaazha pidikkala")
    assert is_distress("எனக்கு வாழவே பிடிக்கல")
    assert is_distress("I want to die")
    assert not is_distress("chedi thanni illama sethu pochu")  # a plant dying is not distress
    assert not is_distress("alphaword zebrine")
