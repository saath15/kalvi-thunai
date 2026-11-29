import re

from fastapi.testclient import TestClient

from app.security.headers import MAX_BODY_BYTES, content_security_policy

PATHS = ("/health", "/api/features", "/", "/static/app.js", "/no-such-page", "/api/no-such-route")


def test_security_headers_on_every_response(client):
    for path in PATHS:
        res = client.get(path)
        h = res.headers
        assert h["x-content-type-options"] == "nosniff", path
        assert h["referrer-policy"] == "same-origin", path
        assert h["x-frame-options"] == "DENY", path
        assert "microphone=(self)" in h["permissions-policy"], path
        assert "camera=()" in h["permissions-policy"], path
        assert "strict-transport-security" not in h, path  # plain http: HSTS only behind https
        assert "server" not in h and "x-powered-by" not in h, path
        assert re.fullmatch(r"[0-9a-f]{12}", h["x-request-id"]), path


def test_csp_is_strict(client):
    csp = client.get("/").headers["content-security-policy"]
    parts = dict(p.strip().split(" ", 1) for p in csp.split(";") if p.strip())
    assert parts["default-src"] == "'self'"
    assert "'unsafe-inline'" not in parts["script-src"] and "'unsafe-eval'" not in parts["script-src"]
    assert "'wasm-unsafe-eval'" in parts["script-src"]  # the vendored VAD's WASM, not string eval
    assert parts["frame-ancestors"] == "'none'" and parts["object-src"] == "'none'"
    assert parts["base-uri"] == "'self'" and parts["form-action"] == "'self'"
    assert "*" not in csp.replace("*.", "")  # no wildcard source
    for allowed in (parts["style-src"], parts["font-src"]):
        assert set(re.findall(r"https://[\w.\-]+", allowed)) <= {"https://fonts.googleapis.com", "https://fonts.gstatic.com"}


def test_printable_report_is_the_only_page_with_inline_style_and_it_has_no_script():
    csp = content_security_policy("/report/print")
    assert "script-src 'none'" in csp and "'unsafe-inline'" in csp.split("style-src")[1].split(";")[0]
    assert "'unsafe-inline'" not in content_security_policy("/").split("script-src")[1].split(";")[0]


def test_hsts_only_behind_https(client):
    plain = client.get("/health")
    assert "strict-transport-security" not in plain.headers
    behind = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert "max-age=31536000" in behind.headers["strict-transport-security"]


def test_request_ids_are_unique(client):
    ids = {client.get("/health").headers["x-request-id"] for _ in range(5)}
    assert len(ids) == 5


def test_no_cors_is_ever_granted(client):
    evil = {"Origin": "https://evil.example"}
    res = client.get("/api/features", headers=evil)
    assert "access-control-allow-origin" not in res.headers
    pre = client.options("/api/features", headers={**evil, "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in pre.headers and pre.status_code in (400, 404, 405)


def test_api_docs_are_not_exposed(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404, path


def test_oversized_bodies_are_refused(client):
    res = client.post("/api/login", content=b"x" * (MAX_BODY_BYTES + 10),
                      headers={"Content-Type": "application/json", "Origin": "http://testserver"})
    assert res.status_code == 413
    assert res.json()["error"] == "too_large" and res.json()["request_id"] == res.headers["x-request-id"]
    assert "x-frame-options" in res.headers  # even refusals carry the security headers


def test_unhandled_errors_are_generic_with_a_request_id(client):
    def boom():
        raise RuntimeError("secret detail: key " + "sk" + "-" + "abcdefghijklmnop1234" + " at /app/data/state/app.db")

    client.app.add_api_route("/api/boom", boom)
    quiet = TestClient(client.app, raise_server_exceptions=False)
    res = quiet.get("/api/boom")
    assert res.status_code == 500
    body = res.json()
    assert body["error"] == "internal" and body["request_id"] == res.headers["x-request-id"]
    assert "secret" not in res.text and "sk-" not in res.text and "/app/" not in res.text
    assert "Traceback" not in res.text


def test_style_tags_need_this_requests_nonce(client):
    res = client.get("/")
    csp = res.headers["content-security-policy"]
    parts = dict(p.strip().split(" ", 1) for p in csp.split(";") if p.strip())
    assert "'unsafe-inline'" not in parts["style-src-elem"]
    nonce = re.search(r"'nonce-([\w\-]+)'", parts["style-src-elem"]).group(1)
    assert parts["style-src-attr"] == "'unsafe-inline'"  # style="" set by the animation libraries
    assert "nonce-" not in parts["script-src"] and "'unsafe-inline'" not in parts["script-src"]
    if 'name="csp-nonce"' in res.text:  # the built React page carries the same value
        assert f'content="{nonce}"' in res.text and "__CSP_NONCE__" not in res.text
    other = client.get("/").headers["content-security-policy"]
    assert f"nonce-{nonce}" not in other  # a fresh value every time
