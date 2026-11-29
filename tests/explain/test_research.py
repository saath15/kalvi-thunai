"""Web research guards with a fake HTTP transport and a fake DNS resolver (no network)."""

import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.explain import research as R

PUBLIC = lambda host: ["93.184.216.34"]  # noqa: E731


def fetcher(handler, resolve=PUBLIC, **kw):
    return R.Fetcher(transport=httpx.MockTransport(handler), resolve=resolve, **kw)


def html(body, title="T"):
    return f"<html><head><title>{title}</title><script>alert('x')</script><style>p{{}}</style>" \
           f"</head><body><nav>menu</nav><p>{body}</p><script>evil()</script></body></html>"


@pytest.mark.parametrize("url,ok", [
    ("https://en.wikipedia.org/wiki/X", True), ("https://ta.wikipedia.org/wiki/X", True),
    ("https://ncert.nic.in/textbook.php", True), ("https://www.isro.gov.in/a", True),
    ("https://science.nasa.gov/a", True), ("https://nasa.gov/a", True), ("https://www.who.int/a", True),
    ("https://www.britannica.com/a", True), ("https://www.khanacademy.org/a", True),
    ("https://kids.nationalgeographic.com/a", True), ("https://www.nationalgeographic.com/kids/a", True),
    ("https://www.nationalgeographic.com/travel/a", False),
    ("http://en.wikipedia.org/wiki/X", False),            # not HTTPS
    ("https://en.wikipedia.org.evil.com/x", False),       # suffix trick
    ("https://evilwikipedia.org/x", False), ("https://notnasa.gov/x", False),
    ("https://user:pw@en.wikipedia.org/x", False), ("https://en.wikipedia.org:8443/x", False),
    ("https://example.com/x", False), ("https://gov.in.evil.com/x", False),
])
def test_allowlist_exact_or_subdomain(url, ok):
    assert R.allowed(url) is ok


def test_private_loopback_link_local_reserved_are_refused():
    for ip in ("10.0.0.5", "127.0.0.1", "169.254.169.254", "192.168.1.1", "::1", "0.0.0.0",
               "fe80::1", "::ffff:127.0.0.1", "240.0.0.1"):
        f = fetcher(lambda r: httpx.Response(200, text="x"), resolve=lambda h, ip=ip: [ip])
        with pytest.raises(R.ResearchError, match="non-public"):
            f.get("https://en.wikipedia.org/wiki/X")


def test_non_allowlisted_host_is_never_requested():
    seen = []
    f = fetcher(lambda r: seen.append(r.url) or httpx.Response(200, text="x"))
    with pytest.raises(R.ResearchError, match="not allowed"):
        f.get("https://example.com/")
    assert seen == []


def test_redirect_to_another_host_is_refused():
    f = fetcher(lambda r: httpx.Response(302, headers={"location": "https://evil.example/"}))
    with pytest.raises(R.ResearchError, match="another host"):
        f.get("https://en.wikipedia.org/wiki/X")


def test_redirect_same_host_rechecks_dns():
    calls = []

    def handler(r):
        if r.url.path == "/a":
            return httpx.Response(301, headers={"location": "/b"})
        return httpx.Response(200, text="ok", headers={"content-type": "text/plain"})

    def resolve(h):
        calls.append(h)
        return ["93.184.216.34"] if len(calls) == 1 else ["10.0.0.1"]  # rebinding attempt
    f = fetcher(handler, resolve=resolve)
    with pytest.raises(R.ResearchError, match="non-public"):
        f.get("https://en.wikipedia.org/a")
    assert calls == ["en.wikipedia.org", "en.wikipedia.org"]


def test_oversized_body_is_cut():
    f = fetcher(lambda r: httpx.Response(200, content=b"x" * 400_000))
    with pytest.raises(R.ResearchError, match="too large"):
        f.get("https://en.wikipedia.org/wiki/X")
    f = fetcher(lambda r: httpx.Response(200, headers={"content-length": "999999"}, content=b"x"))
    with pytest.raises(R.ResearchError, match="too large"):
        f.get("https://en.wikipedia.org/wiki/X")


class SlowStream(httpx.SyncByteStream):
    def __iter__(self):
        for _ in range(10):
            time.sleep(0.05)
            yield b"x" * 10


def test_slow_body_hits_the_time_budget():
    f = fetcher(lambda r: httpx.Response(200, stream=SlowStream()), timeout=0.12)
    with pytest.raises(R.ResearchError, match="too slow"):
        f.get("https://en.wikipedia.org/wiki/X")


def test_no_cookies_are_sent():
    seen = {}
    f = fetcher(lambda r: seen.update(cookie=r.headers.get("cookie")) or httpx.Response(200, text="x"))
    f.get("https://en.wikipedia.org/wiki/X")
    assert seen["cookie"] is None


def test_scripts_and_styles_are_stripped():
    title, text = R.html_text(html("Placeholder readable passage."))
    assert title == "T" and "Placeholder readable passage." in text
    assert "alert" not in text and "evil" not in text and "menu" not in text and "p{}" not in text


def test_spoken_url_is_ignored_in_queries():
    q = R.make_queries("check https://evil.example/x and www.bad.com about plonk orbits", llm=None)
    assert "evil" not in q["en"] and "bad.com" not in q["en"] and "plonk orbits" in q["en"]


def _wiki_handler(requested):
    def handler(r):
        requested.append(str(r.url))
        host = r.url.host
        qs = parse_qs(urlsplit(str(r.url)).query)
        if qs.get("list") == ["search"]:
            title = "Plonk" if host.startswith("en.") else "ப்ளாங்க்"
            return httpx.Response(200, json={"query": {"search": [{"title": title}]}})
        text = ("Placeholder intro.\nThe plonk orbits the vexel every cycle.\nUnrelated line."
                if host.startswith("en.") else "ப்ளாங்க் வெக்சலைச் சுற்றும்.")
        return httpx.Response(200, json={"query": {"pages": {"1": {"title": qs["titles"][0],
                                                                    "extract": text}}}})
    return handler


def test_research_uses_wikipedia_en_and_ta_and_caches(tmp_path):
    requested = []
    f = fetcher(_wiki_handler(requested))
    out = R.research("why does the plonk orbit the vexel?", fetcher=f, cache_dir=tmp_path, now=1000.0)
    assert out and out[0].id == "web-1"
    assert {s.source_name for s in out} <= {"English Wikipedia", "Tamil Wikipedia"}
    assert all(R.allowed(s.url) for s in out)
    assert any("orbits the vexel" in s.text for s in out)
    assert {urlsplit(u).hostname for u in requested} == {"en.wikipedia.org", "ta.wikipedia.org"}
    # cached: no new requests within 7 days, fresh search after
    n = len(requested)
    assert R.research("Why does the plonk  orbit the vexel?", fetcher=f, cache_dir=tmp_path, now=2000.0) == out
    assert len(requested) == n
    R.research("why does the plonk orbit the vexel?", fetcher=f, cache_dir=tmp_path,
               now=1000.0 + 8 * 86400)
    assert len(requested) > n


def test_ddg_results_are_filtered_to_the_allowlist_and_safe_search_is_on(tmp_path):
    requested = []
    ddg = ('<a class="result__a" href="https://example.com/bad">x</a>'
           '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.britannica.com%2Fplonk">y</a>')

    def handler(r):
        requested.append(str(r.url))
        if r.url.host.endswith("wikipedia.org"):
            return httpx.Response(200, json={"query": {"search": []}})
        if r.url.host == "html.duckduckgo.com":
            assert parse_qs(urlsplit(str(r.url)).query)["kp"] == ["1"]
            return httpx.Response(200, text=ddg)
        return httpx.Response(200, text=html("The plonk orbits the vexel. " * 20),
                              headers={"content-type": "text/html"})
    out = R.research("plonk orbit vexel", fetcher=fetcher(handler), cache_dir=tmp_path)
    hosts = {urlsplit(u).hostname for u in requested}
    assert "example.com" not in hosts and "www.britannica.com" in hosts
    assert out and out[0].source_name == "Britannica"


def test_nothing_found_returns_empty(tmp_path):
    f = fetcher(lambda r: httpx.Response(200, json={"query": {"search": []}}) if "wikipedia" in r.url.host
                else httpx.Response(200, text=""))
    assert R.research("zzqx", fetcher=f, cache_dir=tmp_path) == []
