"""The React build (frontend/dist) is served at / with an SPA fallback, without shadowing the API."""

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app


@pytest.fixture
def spa(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<!doctype html><div id="root"></div>', encoding="utf-8")
    (dist / "assets" / "app-123.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "vendor" / "vad").mkdir(parents=True)
    (dist / "vendor" / "vad" / "ort.mjs").write_text("export {}", encoding="utf-8")
    (dist / "vendor" / "vad" / "ort.wasm").write_bytes(b"\0asm")
    (tmp_path / "secret.txt").write_text("outside dist", encoding="utf-8")
    settings = load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs")})
    return TestClient(create_app(settings, frontend_dist=dist))


def test_root_serves_the_react_build(spa):
    res = spa.get("/")
    assert res.status_code == 200
    assert 'id="root"' in res.text
    assert res.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/app/learn", "/profiles", "/signup", "/login/abc", "/admin", "/intro"])
def test_client_routes_fall_back_to_index(spa, path):
    res = spa.get(path)
    assert res.status_code == 200
    assert 'id="root"' in res.text


def test_built_files_and_types(spa):
    js = spa.get("/assets/app-123.js")
    assert js.status_code == 200
    assert "immutable" in js.headers["cache-control"]
    assert "javascript" in spa.get("/vendor/vad/ort.mjs").headers["content-type"]
    assert spa.get("/vendor/vad/ort.wasm").headers["content-type"] == "application/wasm"


def test_missing_file_is_404_not_index(spa):
    assert spa.get("/assets/nope.js").status_code == 404


def test_backend_routes_are_not_shadowed(spa):
    assert spa.get("/health").json()["status"] == "ok"
    assert spa.get("/api/topics").status_code == 401  # signed in only
    assert spa.get("/topics").status_code == 404  # the old open route is gone, not the HTML app
    assert spa.get("/static/app.js").status_code == 200
    assert spa.get("/api/features").json()["demo_mode"] is True
    # An API path the backend does not have is a JSON 404, never the HTML app.
    res = spa.get("/api/not-built-yet")
    assert res.status_code == 404
    assert res.json() == {"detail": "Not Found"}
    with spa.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"


def test_no_path_traversal_out_of_dist(spa):
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
        res = spa.get(path)
        assert "outside dist" not in res.text
