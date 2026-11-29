"""Careful web research for doubts the books do not cover. Server-side only.

Order: the Wikipedia search API (English and Tamil; free, no key), then a DuckDuckGo HTML query
restricted to the trusted sites with safe search on. Only allowlisted hosts are fetched, only
over HTTPS, with an SSRF guard (every resolved address must be public, before the first request
and after every redirect), redirects only within the same host, a 4 second budget, a 300 KB cap,
no cookies, and scripts and styles stripped. Only queries generated from the question go out:
never a URL the student said or typed, and never their name, class or school.

Fetched text is untrusted data. The ladder puts it in DATA fences (app/security/policy) and
claim-checks every science sentence against these passages exactly as for the book.
Results are cached on disk by normalised question for 7 days (data/cache/research, git-ignored).
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Iterable, Optional
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit

import httpx

from ..config import ROOT
from .claims import content_terms
from .types import Source

CACHE_DIR = ROOT / "data" / "cache" / "research"
CACHE_TTL = 7 * 86400
TIMEOUT_S = 4.0
MAX_BYTES = 300_000
MAX_REDIRECTS = 3
PASSAGE_CHARS = 700
MAX_PASSAGES = 4
UA = "KalviThunai-study-helper/1.0 (educational; server-side)"

# exact host -> display name
EXACT = {
    "en.wikipedia.org": "English Wikipedia", "ta.wikipedia.org": "Tamil Wikipedia",
    "ncert.nic.in": "NCERT", "britannica.com": "Britannica", "www.britannica.com": "Britannica",
    "kids.nationalgeographic.com": "National Geographic Kids",
    "www.khanacademy.org": "Khan Academy", "khanacademy.org": "Khan Academy",
}
# host suffix -> display name (subdomains allowed)
SUFFIX = {".nasa.gov": "NASA", ".who.int": "WHO", ".gov.in": "Government of India",
          ".nic.in": "Government of India", ".britannica.com": "Britannica",
          ".khanacademy.org": "Khan Academy"}
BARE_SUFFIX_HOSTS = {"nasa.gov": "NASA", "who.int": "WHO"}
NATGEO = "www.nationalgeographic.com"  # only its /kids pages
SEARCH_HOSTS = {"html.duckduckgo.com"}  # search endpoint (results are filtered by the allowlist)
DDG_SITES = ["en.wikipedia.org", "ta.wikipedia.org", "ncert.nic.in", "britannica.com", "nasa.gov",
             "who.int", "khanacademy.org", "kids.nationalgeographic.com"]


class ResearchError(Exception):
    pass


def source_name(url: str) -> Optional[str]:
    """Display name when the URL is on the trusted allowlist (HTTPS only), else None."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return None
    if parts.port not in (None, 443):
        return None
    if host in EXACT:
        return EXACT[host]
    if host in BARE_SUFFIX_HOSTS:
        return BARE_SUFFIX_HOSTS[host]
    if host == NATGEO and (parts.path == "/kids" or parts.path.startswith("/kids/")):
        return "National Geographic Kids"
    for suffix, name in SUFFIX.items():
        if host.endswith(suffix):
            return name
    return None


def allowed(url: str) -> bool:
    return source_name(url) is not None


def _default_resolve(host: str) -> list[str]:
    return list({ai[4][0] for ai in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})


def public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    return not (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved
                or addr.is_multicast or addr.is_unspecified
                or (addr.version == 6 and addr.ipv4_mapped is not None
                    and not public_ip(str(addr.ipv4_mapped))))


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "head", "nav", "footer", "form",
            "iframe", "button"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.out: list[str] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1
        if tag == "title":
            self._in_title = True
        if tag in ("p", "br", "li", "h1", "h2", "h3", "div", "tr"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if not self.depth:
            self.out.append(data)


def html_text(html: str) -> tuple[str, str]:
    p = _Text()
    try:
        p.feed(html)
    except Exception:  # noqa: BLE001 - malformed markup: keep what was parsed
        pass
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(p.out))
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return " ".join(p.title.split()), text


class Fetcher:
    """Guarded HTTPS fetches. `transport` and `resolve` are injectable for tests."""

    def __init__(self, transport: Optional[httpx.BaseTransport] = None,
                 resolve: Callable[[str], list[str]] = _default_resolve,
                 timeout: float = TIMEOUT_S, max_bytes: int = MAX_BYTES) -> None:
        self.transport = transport
        self.resolve = resolve
        self.timeout = timeout
        self.max_bytes = max_bytes

    def _check(self, url: str, *, search: bool = False) -> str:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        ok = (search and parts.scheme == "https" and host in SEARCH_HOSTS) or allowed(url)
        if not ok:
            raise ResearchError("host not allowed")
        try:
            ips = self.resolve(host)
        except OSError as exc:
            raise ResearchError("dns failed") from exc
        if not ips or not all(public_ip(ip) for ip in ips):
            raise ResearchError("non-public address")
        return host

    def get(self, url: str, *, search: bool = False) -> tuple[str, str, str]:
        """Return (final_url, content_type, body_text). Raises ResearchError on any guard."""
        deadline = time.monotonic() + self.timeout
        host = self._check(url, search=search)
        with httpx.Client(transport=self.transport, follow_redirects=False, timeout=self.timeout,
                          headers={"User-Agent": UA, "Accept-Language": "en,ta"},
                          cookies=None, trust_env=False) as client:
            for _ in range(MAX_REDIRECTS + 1):
                with client.stream("GET", url) as res:
                    if res.status_code in (301, 302, 303, 307, 308):
                        nxt = urljoin(url, res.headers.get("location", ""))
                        if (urlsplit(nxt).hostname or "").lower() != host:
                            raise ResearchError("redirect to another host")
                        self._check(nxt, search=search)
                        url = nxt
                        continue
                    if res.status_code != 200:
                        raise ResearchError(f"http {res.status_code}")
                    size = int(res.headers.get("content-length") or 0)
                    if size > self.max_bytes:
                        raise ResearchError("too large")
                    buf = bytearray()
                    for chunk in res.iter_bytes():
                        buf += chunk
                        if len(buf) > self.max_bytes:
                            raise ResearchError("too large")
                        if time.monotonic() > deadline:
                            raise ResearchError("too slow")
                    ctype = res.headers.get("content-type", "")
                    return url, ctype, bytes(buf).decode(res.encoding or "utf-8", errors="replace")
        raise ResearchError("too many redirects")


# ---- search ---------------------------------------------------------------------------------

def wiki_search(f: Fetcher, query: str, lang: str, limit: int = 2) -> list[str]:
    params = urlencode({"action": "query", "list": "search", "srsearch": query, "format": "json",
                        "srlimit": limit, "srprop": ""})
    _u, _c, body = f.get(f"https://{lang}.wikipedia.org/w/api.php?{params}")
    data = json.loads(body)
    return [h["title"] for h in data.get("query", {}).get("search", []) if h.get("title")]


def wiki_extract(f: Fetcher, title: str, lang: str) -> Optional[Source]:
    params = urlencode({"action": "query", "prop": "extracts", "explaintext": 1, "exintro": 0,
                        "exchars": 6000, "redirects": 1, "titles": title, "format": "json"})
    _u, _c, body = f.get(f"https://{lang}.wikipedia.org/w/api.php?{params}")
    pages = json.loads(body).get("query", {}).get("pages", {})
    for p in pages.values():
        text = (p.get("extract") or "").strip()
        if text:
            t = p.get("title") or title
            return Source(id="", text=text, title=t, url=f"https://{lang}.wikipedia.org/wiki/"
                          + quote(t.replace(" ", "_")),
                          source_name=EXACT[f"{lang}.wikipedia.org"])
    return None


def parse_ddg(html: str, limit: int = 4) -> list[str]:
    urls = []
    for href in re.findall(r'class="result__a"[^>]*href="([^"]+)"', html):
        href = href.replace("&amp;", "&")
        if "duckduckgo.com/l/" in href:
            q = parse_qs(urlsplit(urljoin("https://duckduckgo.com", href)).query)
            href = (q.get("uddg") or [""])[0]
        if allowed(href) and href not in urls:
            urls.append(href)
        if len(urls) >= limit:
            break
    return urls


def ddg_search(f: Fetcher, query: str) -> list[str]:
    sites = " OR ".join(f"site:{s}" for s in DDG_SITES)
    params = urlencode({"q": f"{query} ({sites})", "kp": "1"})  # kp=1: strict safe search
    _u, _c, body = f.get(f"https://html.duckduckgo.com/html/?{params}", search=True)
    return parse_ddg(body)


def fetch_page(f: Fetcher, url: str) -> Optional[Source]:
    if not allowed(url):
        return None
    final, ctype, body = f.get(url)
    if "html" not in ctype and not body.lstrip().startswith("<"):
        return None
    title, text = html_text(body)
    if len(text) < 200:
        return None
    return Source(id="", text=text[:20000], title=title or final, url=final,
                  source_name=source_name(final))


# ---- queries and passages -------------------------------------------------------------------

_URLISH = re.compile(r"(?:https?://\S+|www\.\S+|\S+\.(?:com|org|net|in|gov|edu|io|info)\S*)", re.I)


def strip_urls(text: str) -> str:
    """Spoken or typed URLs never become fetches or query text."""
    return " ".join(_URLISH.sub(" ", text).split())


QUERY_TASK = """Turn a school student's science doubt into web search queries for an encyclopedia.
Reply JSON only: {"en": "<3-8 word English query>", "ta": "<2-6 word Tamil query in Tamil script>"}.
Use only the topic words: no names of people asking, no URLs, no personal details."""


def make_queries(question: str, llm: Any = None) -> dict[str, str]:
    q = strip_urls(question)
    out = {"en": q[:120], "ta": q[:120]}
    if llm is None:
        return out
    try:
        from ..book.llm import parse_json
        from ..security.policy import build_messages
        obj = parse_json(llm.complete(build_messages(QUERY_TASK, {"STUDENT QUESTION": q[:500]},
                                                     "Reply now."), max_tokens=80, json_mode=True))
        if isinstance(obj, dict):
            for k in ("en", "ta"):
                v = strip_urls(str(obj.get(k) or ""))[:120]
                if v:
                    out[k] = v
    except Exception:  # noqa: BLE001 - fall back to the question's own words
        pass
    return out


def passages(docs: Iterable[Source], question: str, queries: dict[str, str],
             k: int = MAX_PASSAGES) -> list[Source]:
    want = set(content_terms(" ".join([question, *queries.values()])))
    scored = []
    for d in docs:
        text = d.text
        parts, cur = [], ""
        for para in re.split(r"\n+", text):
            if len(cur) + len(para) > PASSAGE_CHARS and cur:
                parts.append(cur)
                cur = ""
            cur = (cur + " " + para).strip()
        if cur:
            parts.append(cur)
        for pos, ptxt in enumerate(parts[:30]):
            terms = set(content_terms(ptxt))
            score = len(want & terms) - pos * 0.05  # earlier passages define the subject
            if score > 0:
                scored.append((score, d, ptxt))
    scored.sort(key=lambda x: -x[0])
    out = []
    for i, (_s, d, ptxt) in enumerate(scored[:k], start=1):
        out.append(Source(id=f"web-{i}", text=ptxt, title=d.title, url=d.url,
                          source_name=d.source_name))
    return out


# ---- cache and entry point ------------------------------------------------------------------

def _norm(q: str) -> str:
    return " ".join(strip_urls(q).lower().split())


def _cache_file(question: str, cache_dir: Path) -> Path:
    return cache_dir / (hashlib.sha256(_norm(question).encode("utf-8")).hexdigest()[:32] + ".json")


def research(question: str, *, llm: Any = None, fetcher: Optional[Fetcher] = None,
             cache_dir: Optional[Path] = CACHE_DIR, use_ddg: bool = True,
             now: Optional[float] = None) -> list[Source]:
    """Trusted passages for the question, or [] (then the ladder's last resort applies)."""
    now = time.time() if now is None else now
    if cache_dir is not None:
        path = _cache_file(question, cache_dir)
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
            if now - rec["ts"] < CACHE_TTL:
                return [Source(**s) for s in rec["passages"]]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    f = fetcher or Fetcher()
    queries = make_queries(question, llm)
    def wiki(lang: str) -> list[Source]:
        try:
            return [d for t in wiki_search(f, queries[lang], lang, limit=1)
                    if (d := wiki_extract(f, t, lang))]
        except (ResearchError, httpx.HTTPError, ValueError, KeyError):
            return []

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:  # English and Tamil Wikipedia side by side
        docs: list[Source] = [d for found_docs in pool.map(wiki, ("en", "ta")) for d in found_docs]
    found = passages(docs, question, queries)
    if not found and use_ddg:
        try:
            for url in ddg_search(f, queries["en"])[:2]:
                try:
                    d = fetch_page(f, url)
                except (ResearchError, httpx.HTTPError):
                    d = None
                if d:
                    docs.append(d)
        except (ResearchError, httpx.HTTPError):
            pass
        found = passages(docs, question, queries)
    if cache_dir is not None and found:
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            _cache_file(question, cache_dir).write_text(json.dumps(
                {"ts": now, "passages": [s.model_dump() for s in found]}, ensure_ascii=False),
                encoding="utf-8")
        except OSError:
            pass
    return found
