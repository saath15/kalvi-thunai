"""Print-friendly HTML report. "Download PDF" is the browser's own Save as PDF.

Deliberate: server-side PDF engines (WeasyPrint and friends) need system libraries and Tamil
fonts we cannot install or check here, while the student's browser already shapes Tamil text
correctly. Every value is HTML-escaped.
"""

from __future__ import annotations

from html import escape

PRINT_CSS = """
:root { --green: #2e7d4f; --green-soft: #e8f5ec; --line: #cfe6d7; --ink: #1d2b22; --muted: #5b6b61; }
* { box-sizing: border-box; }
html, body { background: #ffffff; color: var(--ink); margin: 0; }
body { font-family: "Noto Sans Tamil", "Noto Sans", "Nirmala UI", "Latha", "Tamil Sangam MN",
       "Tamil MN", system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
       font-size: 14px; line-height: 1.5; padding: 24px 16px; max-width: 820px; margin: 0 auto; }
h1 { color: var(--green); font-size: 22px; margin: 0 0 2px; }
h2 { color: var(--green); font-size: 16px; margin: 20px 0 8px; padding-bottom: 4px;
     border-bottom: 2px solid var(--line); break-after: avoid; }
.sub { color: var(--muted); margin: 0 0 12px; }
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; }
.stat { background: var(--green-soft); border: 1px solid var(--line); border-radius: 10px; padding: 10px; }
.stat b { display: block; font-size: 20px; color: var(--green); }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { background: var(--green-soft); font-weight: 600; }
tr { break-inside: avoid; }
ul { padding-left: 20px; margin: 4px 0; }
li { margin: 4px 0; break-inside: avoid; }
.ta { display: block; color: var(--muted); }
.band { display: inline-block; padding: 1px 8px; border-radius: 999px; background: var(--green-soft);
        border: 1px solid var(--line); font-size: 12px; white-space: nowrap; }
.empty { color: var(--muted); font-style: italic; }
.toolbar { display: flex; gap: 8px; justify-content: flex-end; margin-bottom: 12px; }
.toolbar button { font: inherit; background: var(--green); color: #fff; border: 0; border-radius: 8px;
                  padding: 8px 14px; cursor: pointer; }
.foot { color: var(--muted); font-size: 12px; margin-top: 24px; }
@page { size: A4; margin: 14mm 12mm; }
@media print {
  body { padding: 0; max-width: none; font-size: 11.5pt; }
  .no-print, nav, button { display: none !important; }
  .stat, th, .band { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  a { color: inherit; text-decoration: none; }
}
"""

PERIOD_LABEL = {"week": ("Last 7 days", "கடந்த 7 நாட்கள்"),
                "month": ("Last 30 days", "கடந்த 30 நாட்கள்"),
                "all": ("All time", "இதுவரை")}


def _e(v) -> str:
    return escape("" if v is None else str(v))


def _two(en, ta) -> str:
    out = _e(en)
    if ta and ta != en:
        out += f'<span class="ta" lang="ta">{_e(ta)}</span>'
    return out


def _page(p) -> str:
    return f"p. {_e(p)}" if p else "-"


def render(report: dict) -> str:
    prof = report["profile"]
    en_p, ta_p = PERIOD_LABEL[report["period"]]
    ideas = report["ideas"]
    minutes = report["minutes"]
    minutes = int(minutes) if float(minutes).is_integer() else minutes
    stats = [("Minutes practised", "பயிற்சி நிமிடங்கள்", minutes),
             ("Topics", "பாடங்கள்", len(report["topics_taught"])),
             ("Ideas explained well", "நன்றாக விளக்கிய கருத்துகள்", ideas["covered"]),
             ("Partly explained", "பாதி விளக்கியவை", ideas["partly"]),
             ("To practise", "பயிற்சி செய்ய வேண்டியவை", ideas["missing"]),
             ("Days in a row", "தொடர் நாட்கள்", report["streak_days"])]
    stat_html = "".join(f'<div class="stat"><b>{_e(v)}</b>{_two(en, ta)}</div>' for en, ta, v in stats)

    def rows(items, cols):
        if not items:
            return '<p class="empty">Nothing here yet. / இன்னும் இல்லை.</p>'
        head = "".join(f"<th>{c}</th>" for c, _ in cols)
        body = "".join("<tr>" + "".join(f"<td>{fn(i)}</td>" for _, fn in cols) + "</tr>" for i in items)
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    topics = rows(report["topics_taught"], [
        ("Topic", lambda t: _two(t["title_en"], t["title_ta"])), ("Page", lambda t: _page(t["page"]))])
    weakest = rows(report["weakest"], [
        ("Idea", lambda w: _two(w["idea_en"], w["idea_ta"])),
        ("Topic", lambda w: _two(w["topic_title_en"], w["topic_title_ta"])),
        ("Page", lambda w: _page(w["page"])),
        ("", lambda w: f'<span class="band">{_two(w["label"]["en"], w["label"]["ta"])}</span>')])
    gaps = rows(report["gaps"]["items"], [
        ("Idea", lambda g: _two(g["idea_en"], g["idea_ta"])),
        ("Builds on", lambda g: _two(g["prerequisite"]["title_en"], g["prerequisite"]["title_ta"])
         + (f' (Class {_e(g["prerequisite"]["class"])})' if g["prerequisite"]["class"] else "")),
        ("", lambda g: "Fixed / சரிசெய்யப்பட்டது" if g["fixed"] else "Working on it / பயிற்சியில்")])
    nxt = rows(report["next_topics"], [
        ("Topic", lambda t: _two(t["title_en"], t["title_ta"])), ("Page", lambda t: _page(t["page"])),
        ("Why", lambda t: {"revisit_due": "Revisit due / திருப்பிப் பார்க்கும் நேரம்",
                           "practice": "A little more practice / இன்னும் கொஞ்சம் பயிற்சி",
                           "new": "Next new topic / அடுத்த புதிய தலைப்பு"}[t["reason"]])])
    tips = ("<ul>" + "".join(f"<li>{_two(t['en'], t['ta'])}</li>" for t in report["tips"]) + "</ul>"
            if report["tips"] else '<p class="empty">Keep going! / தொடருங்கள்!</p>')
    return f"""<!doctype html>
<html lang="ta"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Study report - {_e(prof["display_name"])}</title>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+Tamil:wght@400;600&display=swap">
<style>{PRINT_CSS}</style></head>
<body>
<div class="toolbar no-print"><button type="button" onclick="window.print()">Save as PDF / Print</button></div>
<h1>{_e(prof["display_name"])} - Study report <span class="ta" lang="ta">படிப்பு அறிக்கை</span></h1>
<p class="sub">Class {_e(prof["class"])} · {_e(en_p)} / {_e(ta_p)} · until {_e((report["until"] or "")[:10])}</p>
<div class="stats">{stat_html}</div>
<h2>Topics studied / படித்த பாடங்கள்</h2>{topics}
<h2>Ideas to practise / பயிற்சி செய்ய வேண்டிய கருத்துகள்</h2>{weakest}
<h2>Earlier topics it builds on / அடிப்படைத் தலைப்புகள்</h2>{gaps}
<h2>How to improve / மேம்படுத்த வழிகள்</h2>{tips}
<h2>Next to study / அடுத்து படிக்க</h2>{nxt}
<p class="foot">Kalvi Thunai · pages are the printed page numbers of the textbook.</p>
</body></html>"""
