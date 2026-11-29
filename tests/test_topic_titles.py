"""Topic titles are whole headings: a heading that wrapped onto two lines in the book is joined."""

import json
import re

from app.config import ROOT

BAD_END = re.compile(r"(\b(and|of|the|in|to|for|with|on|by|a|an)|[,\-–:])\s*$", re.I)


def test_no_title_is_cut_off():
    topics = json.loads((ROOT / "data" / "topics.json").read_text(encoding="utf-8"))["topics"]
    cut = [(t["id"], t["title_en"]) for t in topics if BAD_END.search(t["title_en"].strip())]
    assert cut == []


def test_the_wrapped_class9_headings_are_whole():
    topics = {t["id"]: t for t in json.loads((ROOT / "data" / "topics.json").read_text(encoding="utf-8"))["topics"]}
    if "c9-1.6b" not in topics:  # Class 9 not in this checkout
        return
    assert topics["c9-1.6b"]["title_en"] == "Vernier Caliper and Screw Gauge"
    assert topics["c9-1.9"]["title_en"] == "Accuracy in Measurements"
    assert topics["c9-17.1"]["title_en"] == "Classification of Living Organisms"
