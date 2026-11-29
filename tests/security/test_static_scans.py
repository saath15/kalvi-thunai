"""Scans of our own source for risky patterns, so a later change cannot quietly add one."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_no_raw_html_rendering_in_the_frontend():
    src = ROOT / "frontend" / "src"
    if not src.exists():
        pytest.skip("no frontend sources")
    banned = ("dangerouslySetInnerHTML", ".innerHTML", "insertAdjacentHTML", "document.write", "outerHTML =")
    for path in src.rglob("*"):
        if path.is_file() and path.suffix in {".ts", ".tsx", ".js", ".jsx"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for needle in banned:
                assert needle not in text, f"{needle} in {path.relative_to(ROOT)}"


# SQL built with f-strings is allowed only for these reviewed interpolations, by file:
#  - app/auth/store.py: a constant column list, and an assignment list made from keys that were
#    first filtered through a fixed whitelist (checked below);
#  - app/db.py: a migration script from the static MIGRATIONS list and its integer index (PRAGMA
#    user_version cannot take a bound parameter).
_ALLOWED_SQL_INTERPOLATIONS = {"app/auth/store.py": {"_COLS", "sets"}, "app/db.py": {"script", "number"}}
_F_SQL = re.compile(r"""\.execute(?:many|script)?\(\s*f(?P<q>["'])(?P<body>.*?)(?P=q)""", re.S)


def test_sql_is_parameterised():
    found = []
    for path in (ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for m in _F_SQL.finditer(text):
            names = set(re.findall(r"\{([^}]+)\}", m.group("body")))
            allowed = _ALLOWED_SQL_INTERPOLATIONS.get(path.relative_to(ROOT).as_posix(), set())
            if not names <= allowed:
                found.append(f"{path.relative_to(ROOT)}: {sorted(names - allowed)}")
    assert not found, "f-string SQL with unreviewed interpolation: " + "; ".join(found)
    store = (ROOT / "app" / "auth" / "store.py").read_text(encoding="utf-8")
    assert "_PATCHABLE" in store and "k in _PATCHABLE" in store  # the whitelist behind `sets`


def test_no_percent_or_format_built_sql():
    bad = []
    for path in (ROOT / "app").rglob("*.py"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.execute\w*\(\s*[\"'][^\"']*(?:SELECT|INSERT|UPDATE|DELETE)[^\"']*[\"']\s*(?:%|\.format)", line, re.I):
                bad.append(f"{path.relative_to(ROOT)}:{n}")
    assert not bad, bad


def test_no_wildcard_cors_in_the_app():
    for path in (ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "CORSMiddleware" not in text, path
        assert "Access-Control-Allow-Origin" not in text, path


def test_docker_image_runs_hardened():
    docker = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "--no-server-header" in docker
    user = re.findall(r"^USER\s+(\S+)", docker, re.M)
    assert user and user[-1] not in {"root", "0"}, "the app must not run as root"
    assert ".env" not in re.sub(r"#.*", "", " ".join(re.findall(r"^(?:COPY|ADD)\s+.*$", docker, re.M)))
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert re.search(r"read_only:\s*true", compose)
    assert "cap_drop" in compose and "ALL" in compose
    assert "no-new-privileges:true" in compose.replace(" ", "")


def test_dockerignore_keeps_secrets_and_state_out_of_the_image():
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    for needed in (".env", "data/state/", "logs/"):
        assert needed in ignore, needed


def test_built_frontend_leaks_no_internals():
    dist = ROOT / "frontend" / "dist"
    if not dist.exists():
        pytest.skip("frontend is not built")
    forbidden = ("api.sarvam.ai", "generativelanguage", "sarvam-105b", "saaras", "bulbul", "gemini-",
                 "api-subscription-key", "SARVAM_API_KEY", "GEMINI_API_KEY", "RULES THAT NEVER CHANGE",
                 "kt-internal", "reasoning_effort")
    for path in dist.rglob("*"):
        if path.is_file() and path.suffix in {".js", ".css", ".html", ".json", ".map", ".webmanifest"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for needle in forbidden:
                assert needle not in text, f"{needle!r} in built file {path.relative_to(ROOT)}"


def test_audio_worklets_are_files_never_blob_urls():
    """Worklets fall under script-src, which does not allow blob: (the mic would never start)."""
    src = ROOT / "frontend" / "src"
    if not src.exists():
        pytest.skip("no frontend sources")
    for path in src.rglob("*.ts*"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert "createObjectURL(new Blob([" not in text or "addModule" not in text, path
    worklet = ROOT / "frontend" / "public" / "pcm-capture-worklet.js"
    assert 'registerProcessor("kalvi-pcm-capture"' in worklet.read_text(encoding="utf-8")
