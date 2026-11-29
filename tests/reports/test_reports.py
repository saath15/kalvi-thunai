import json

import pytest

from app.reports import build
from app.reports.catalog import Catalog

from .conftest import A_SECRET, B_SECRET, DAY, ORIGIN, ProgressStore, lesson, login

RANKING_WORDS = ("rank", "position", "compare", "comparison", "best", "worst", "top", "percentile",
                 "sibling", "leader")


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


@pytest.fixture
def scenario(family, conn, now):
    """Child A: a realistic fortnight. Child B: one strong lesson."""
    a, b = family
    s = ProgressStore(conn)
    lesson(s, a["id"], "t8a", [("t8a-i1", "covered"), ("t8a-i2", "partly"),
                               ("t8a-i3", "missing"), ("t8a-i4", "missing")], now - 4 * DAY)
    s.schedule_revisits(a["id"], "t8a", now=now - 4 * DAY)  # 3-day revisit is now due
    open_gap = s.record_gap(a["id"], "t8a", "t8a-i3", "c6-sec-x", now=now - 4 * DAY)
    fixed_gap = s.record_gap(a["id"], "t8a", "t8a-i4", "unknown-sec", now=now - 4 * DAY)
    s.fix_gap(fixed_gap, now=now - 3 * DAY)
    lesson(s, a["id"], "t8b", [("t8b-i1", "covered"), ("t8b-i2", "covered")], now - DAY)
    sid = s.start_session(a["id"], "t8b", kind="doubt", now=now - 400)
    s.end_session(sid, now=now - 100)
    lesson(s, a["id"], "t8c", [("t8c-i1", "missing")], now - 20 * DAY)
    for k in range(3):  # child B: every idea explained well, three times
        lesson(s, b["id"], "t9a", [(f"t9a-i{i}", "covered") for i in range(1, 5)],
               now - (10 - k) * DAY)
    return a, b, open_gap, fixed_gap


def test_week_report_every_field(client, scenario):
    a, *_ , open_gap, fixed_gap = scenario
    login(client, "kavin", A_SECRET)
    r = client.get("/api/reports/me?period=week")
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["period"] == "week" and rep["since"] and rep["until"]
    assert rep["profile"]["id"] == a["id"] and rep["profile"]["class"] == 8
    assert rep["minutes"] == 25.0 and rep["sessions"] == 3
    assert [t["topic_id"] for t in rep["topics_taught"]] == ["t8a", "t8b"]
    assert rep["topics_taught"][0]["title_en"] == "Title t8a" and rep["topics_taught"][0]["page"] == 10
    assert rep["ideas"] == {"covered": 3, "partly": 1, "missing": 2}
    assert rep["streak_days"] == 2
    # weakest: the two missing ideas first, with real titles and printed pages
    first_two = {w["idea_id"] for w in rep["weakest"][:2]}
    assert first_two == {"t8a-i3", "t8a-i4"}
    w = next(x for x in rep["weakest"] if x["idea_id"] == "t8a-i4")
    assert w["idea_en"] == "Idea t8a-4" and w["topic_title_en"] == "Title t8a" and w["page"] == 14
    assert w["label"]["en"] == "Needs a little more practice" and w["band"] == "needs_practice"
    assert all(x["band"] != "strong" for x in rep["weakest"])
    assert "t8c-i1" not in {x["idea_id"] for x in rep["weakest"]}  # 20 days ago: not this week
    # gaps: found 2, fixed 1, with the lower-class section title from the packs
    assert rep["gaps"]["found"] == 2 and rep["gaps"]["fixed"] == 1
    g = {x["gap_id"]: x for x in rep["gaps"]["items"]}
    assert g[open_gap]["prerequisite"] == {"id": "c6-sec-x", "title_en": "Lower Title X",
                                           "title_ta": "கீழ் தலைப்பு X", "class": 6, "page": 5,
                                           "known": True}
    assert g[open_gap]["fixed"] is False and g[fixed_gap]["fixed"] is True
    # a prerequisite not in any pack keeps its raw id, never an invented title
    assert g[fixed_gap]["prerequisite"]["title_en"] == "unknown-sec"
    assert g[fixed_gap]["prerequisite"]["known"] is False
    assert [d["topic_id"] for d in rep["due_revisits"]] == ["t8a"]
    assert rep["due_revisits"][0]["interval_days"] == 3
    # next: due revisit first, then topics with weak ideas (weakest first)
    assert [(n["topic_id"], n["reason"]) for n in rep["next_topics"]] == [
        ("t8a", "revisit_due"), ("t8c", "practice"), ("t8b", "practice")]


def test_tips_name_the_specific_idea(client, scenario):
    *_, open_gap, _fixed = scenario
    login(client, "kavin", A_SECRET)
    tips = client.get("/api/reports/me?period=week").json()["tips"]
    kinds = [(t["kind"], t.get("idea_id") or t.get("topic_id")) for t in tips]
    assert kinds == [("open_gap", "t8a-i3"), ("weak_idea", "t8a-i4"),
                     ("partly_idea", "t8a-i2"), ("due_revisit", "t8a")]
    gap_tip = tips[0]
    assert "Idea t8a-3" in gap_tip["en"] and "Lower Title X" in gap_tip["en"] and "6" in gap_tip["en"]
    assert "கருத்து t8a-3" in gap_tip["ta"] and "கீழ் தலைப்பு X" in gap_tip["ta"]
    assert "page 14" in tips[1]["en"] and "14" in tips[1]["ta"]
    assert "Title t8a" in tips[2]["en"] and "3-day" in tips[3]["en"]
    text = json.dumps(tips, ensure_ascii=False).lower()
    for bad in ("fail", "poor", "bad", "weak student", "lazy"):
        assert bad not in text
    assert all("{" not in t["en"] and "{" not in t["ta"] for t in tips)


def test_period_windows(client, scenario):
    login(client, "kavin", A_SECRET)
    month = client.get("/api/reports/me?period=month").json()
    assert month["minutes"] == 35.0 and month["sessions"] == 4
    assert [t["topic_id"] for t in month["topics_taught"]] == ["t8a", "t8b", "t8c"]
    assert month["ideas"] == {"covered": 3, "partly": 1, "missing": 3}
    assert "t8c-i1" in {w["idea_id"] for w in month["weakest"]}
    allp = client.get("/api/reports/me?period=all").json()
    assert allp["since"] is None and allp["minutes"] == 35.0
    assert client.get("/api/reports/me?period=year").status_code == 422


def test_strong_student_gets_next_new_topic_and_no_weak_tips(client, scenario):
    _a, b, *_ = scenario
    login(client, "meena", B_SECRET)
    rep = client.get("/api/reports/me?period=month").json()
    assert rep["profile"]["id"] == b["id"]
    assert rep["weakest"] == [] and rep["gaps"]["items"] == []
    # class 9, English medium: the next unseen topic from topics.json
    assert [(n["topic_id"], n["reason"]) for n in rep["next_topics"]] == [("t9b", "new")]
    assert [t["kind"] for t in rep["tips"]] == ["start_topic"]
    assert "Title t9b" in rep["tips"][0]["en"]


def test_new_student_report_is_empty_but_honest(client, family):
    login(client, "meena", B_SECRET)
    rep = client.get("/api/reports/me").json()
    assert rep["minutes"] == 0 and rep["sessions"] == 0 and rep["streak_days"] == 0
    assert rep["ideas"] == {"covered": 0, "partly": 0, "missing": 0}
    assert [n["topic_id"] for n in rep["next_topics"]] == ["t9a", "t9b"]


def test_student_never_sees_another_students_data(client, scenario):
    login(client, "meena", B_SECRET)
    for url in ("/api/reports/me?period=all", "/api/progress/me",
                "/api/reports/me?period=all&profile_id=1"):
        body = client.get(url).text
        assert "t8a" not in body and "t8b" not in body and "கவின்" not in body


def test_reports_need_a_session(client, family):
    for url in ("/api/reports/me", "/api/reports/me/summary-text", "/api/progress/me"):
        r = client.get(url)
        assert r.status_code == 401 and r.json()["error"] == "not_signed_in"
    r = client.get("/report/print")
    assert r.status_code == 401 and "sign in" in r.text.lower()


def test_family_route_needs_parent_pin(client, scenario):
    login(client, "kavin", A_SECRET)
    r = client.get("/api/family/reports")
    assert r.status_code == 403 and r.json()["error"] == "parent_pin_required"
    client.cookies.clear()
    assert client.get("/api/family/reports").status_code == 403


def test_family_view_one_block_per_child_isolated_no_ranking(client, scenario):
    a, b, *_ = scenario
    assert client.post("/api/family/verify-pin", json={"pin": "9051"}, headers=ORIGIN).status_code == 200
    r = client.get("/api/family/reports?period=month")
    assert r.status_code == 200, r.text
    body = r.json()
    assert [c["profile"]["id"] for c in body["children"]] == [a["id"], b["id"]]  # sign-up order
    block_a, block_b = body["children"]
    assert block_a["report"]["profile"]["id"] == a["id"]
    assert block_b["report"]["profile"]["id"] == b["id"]
    a_text, b_text = json.dumps(block_a, ensure_ascii=False), json.dumps(block_b, ensure_ascii=False)
    for marker in ("t8a", "t8b", "t8c", "c6-sec-x", "unknown-sec"):
        assert marker not in b_text
    assert "t9a" not in a_text
    assert block_b["report"]["minutes"] == 30.0 and block_a["report"]["minutes"] == 35.0
    for k in _keys(body):
        assert not set(k.lower().split("_")) & set(RANKING_WORDS), k


def test_summary_text_in_talk_language(client, scenario):
    login(client, "kavin", A_SECRET)  # talks in Tamil
    r = client.get("/api/reports/me/summary-text?period=week").json()
    assert r["talk_language"] == "tamil" and r["source"] == "template"
    t = r["text"]
    assert t.startswith("கவின்,") and "25 நிமிடம்" in t and "2 நாள்" in t
    assert "கருத்து t8a-" in t and "தலைப்பு t8a" in t  # weak idea and next topic in Tamil
    assert "{" not in t
    login(client, "meena", B_SECRET)  # talks in Tanglish, nothing this week
    t = client.get("/api/reports/me/summary-text?period=week").json()["text"]
    assert t.startswith("Meena Kumar,") and "தலைப்பு t9b" in t


def test_progress_map_every_idea(client, scenario):
    login(client, "kavin", A_SECRET)
    pm = client.get("/api/progress/me").json()
    topics = {t["topic_id"]: t for t in pm["topics"]}
    assert set(topics) == {"t8a", "t8b", "t8c"}
    t8a = {i["idea_id"]: i for i in topics["t8a"]["ideas"]}
    assert t8a["t8a-i1"]["band"] == "growing" and t8a["t8a-i1"]["score"] == 0.5
    assert t8a["t8a-i3"]["band"] == "needs_practice" and t8a["t8a-i3"]["page"] == 13
    t8b = {i["idea_id"]: i for i in topics["t8b"]["ideas"]}
    assert t8b["t8b-i3"] == {**t8b["t8b-i3"], "score": None, "band": "not_tried", "attempts": 0}
    assert topics["t8a"]["total"] == 4 and topics["t8a"]["title_ta"] == "தலைப்பு t8a"
    assert pm["bands"]["needs_practice"]["en"] == "Needs a little more practice"


def test_print_route_html_with_print_stylesheet(client, scenario):
    login(client, "kavin", A_SECRET)
    client.patch("/api/me", json={"display_name": "<b>Kavin</b>"}, headers=ORIGIN)
    r = client.get("/report/print?period=week")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert "@media print" in html and "size: A4" in html and "Noto Sans Tamil" in html
    assert ".no-print, nav, button { display: none !important; }" in html
    assert "&lt;b&gt;Kavin&lt;/b&gt;" in html and "<b>Kavin</b>" not in html
    assert "Lower Title X" in html and "Idea t8a-4" in html and "p. 14" in html
    assert "window.print()" in html


def test_missing_catalog_uses_raw_ids(tmp_path, conn, family, now):
    a, _ = family
    s = ProgressStore(conn)
    lesson(s, a["id"], "not-in-catalog", [("x-idea", "missing")], now - DAY)
    s.record_gap(a["id"], "not-in-catalog", "x-idea", "also-missing", now=now - DAY)
    profile = {"id": a["id"], "display_name": "A", "class": 8, "medium": "tamil",
               "talk_language": "tamil"}
    rep = build.build_report(conn, profile, "week", Catalog(tmp_path / "empty"), now=now)
    assert rep["topics_taught"][0] == {"topic_id": "not-in-catalog", "title_en": "not-in-catalog",
                                       "title_ta": None, "class": None, "chapter": None,
                                       "page": None, "known": False}
    assert rep["weakest"][0]["idea_en"] == "x-idea" and rep["weakest"][0]["page"] is None
    assert rep["tips"][0]["kind"] == "open_gap_noclass"
    assert "also-missing" in rep["tips"][0]["en"]
    assert rep["next_topics"] == [{**rep["topics_taught"][0], "reason": "practice",
                                   "idea_id": "x-idea"}]


def test_learning_style_tip_names_the_topic(client, scenario, conn):
    a, *_ = scenario
    s = ProgressStore(conn)
    s.record_ladder_level(a["id"], "t8b", 2, True)
    s.record_ladder_level(a["id"], "t8a-i2", 2, True)
    login(client, "kavin", A_SECRET)
    rep = client.get("/api/reports/me?period=week").json()
    assert rep["learning_style"]["best_level"] == 2
    assert rep["learning_style"]["label"]["en"] == "Everyday examples"
    assert rep["learning_style"]["topic"]["topic_id"] == "t8a"  # the idea's topic, latest first
    tip = rep["tips"][-1]
    assert tip["kind"] == "learning_style_2" and "Title t8a" in tip["en"] and len(rep["tips"]) == 4
