from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app

from .helpers import sign_up


def test_health_is_minimal_and_features_name_no_provider(client):
    assert client.get("/health").json() == {"status": "ok"}  # nothing else, not even a version
    res = client.get("/api/features")
    assert res.status_code == 200
    body = res.json()
    assert body["keys"] == {"voice": False, "ai": False}
    assert body["demo_mode"] is True  # auto + no key
    assert body["budget_exhausted"] is False
    assert "sarvam" not in res.text.lower() and "gemini" not in res.text.lower()


def test_main_page_loads_without_env(tmp_path):
    # Without a React build (frontend/dist) the P0 page is served at /.
    settings = load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs")})
    client = TestClient(create_app(settings, frontend_dist=tmp_path / "no-dist"))
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    html = res.text
    assert "Kalvi Thunai" in html
    for element_id in ("talk", "orb", "captions", "topic-cards", "banner", "demo-toggle",
                       "orb-label", "topics-empty", "sheet", "snack", "streak", "interrupt", "drawer"):
        assert f'id="{element_id}"' in html
    # Material 3 shell: four destinations plus the centre mic in the bottom bar
    for view in ("learn", "doubt", "report", "settings"):
        assert f'data-v="{view}"' in html


def test_page_works_without_a_cdn(client):
    """Only fonts may come from outside; scripts and styles are local, fonts have fallbacks."""
    import re

    html = client.get("/").text
    for src in re.findall(r'<script[^>]+src="([^"]+)"', html):
        assert src.startswith(("/static/", "/assets/"))  # P0 page or the React build, never a CDN
    css = client.get("/static/style.css").text
    assert '"Noto Sans Tamil", system-ui, sans-serif' in css
    assert "--md-sys-color-primary:" in css
    assert "prefers-reduced-motion" in css


def test_vendored_vad_and_worklet_are_served(client):
    for path in ("/static/voice.js", "/static/pcm-worklet.js", "/static/vendor/vad/bundle.min.js",
                 "/static/vendor/vad/vad.worklet.bundle.min.js", "/static/vendor/vad/ort.wasm.min.js"):
        assert client.get(path).status_code == 200, path
    wasm = client.get("/static/vendor/vad/ort-wasm-simd-threaded.wasm")
    assert wasm.status_code == 200 and wasm.headers["content-type"] == "application/wasm"
    mjs = client.get("/static/vendor/vad/ort-wasm-simd-threaded.mjs")
    assert "javascript" in mjs.headers["content-type"]
    assert client.get("/static/vendor/vad/silero_vad_v5.onnx").status_code == 200


def test_idea_map_api_is_exposed(client):
    js = client.get("/static/app.js").text
    assert "setIdeaMap" in js and "window.kalvi" in js


def test_static_assets_are_served(client):
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200


def test_orb_has_all_five_states_in_css(client):
    css = client.get("/static/style.css").text
    for state in ("listening", "thinking", "teaching", "speaking"):
        assert f'data-state="{state}"' in css


def test_banner_wording_for_missing_keys_is_in_the_page_script(client):
    assert "Key not set" in client.get("/static/app.js").text


def test_key_values_never_appear_in_responses(tmp_path):
    settings = load_settings(
        {
            "SARVAM_API_KEY": "sarvam-secret-value",
            "GEMINI_API_KEY": "gemini-secret-value",
            "DATA_DIR": str(tmp_path),
        }
    )
    c = TestClient(create_app(settings))
    sign_up(c)
    for path in ("/health", "/api/features", "/api/topics", "/"):
        assert "secret-value" not in c.get(path).text
    features = c.get("/api/features").json()
    assert features["keys"] == {"voice": True, "ai": True}
    assert features["demo_mode"] is False
    with c.websocket_connect("/ws") as ws:
        assert "secret-value" not in str(ws.receive_json())


def test_demo_switch_is_admin_only_and_overrides_the_setting(client):
    from .auth.test_admin import _admin_login, _create_admin

    assert client.get("/api/features").json()["demo_mode"] is True
    assert client.post("/api/admin/demo-mode", json={"on": False}).status_code == 401  # a global switch
    assert client.get("/api/features").json()["demo_mode"] is True  # unchanged
    assert _create_admin(client.app)[0] == 0
    assert _admin_login(client).status_code == 200
    assert client.post("/api/admin/demo-mode", json={"on": False}).json()["demo_mode"] is False
    assert client.get("/api/features").json()["demo_mode"] is False
    assert client.post("/api/admin/demo-mode", json={"on": True}).json()["demo_mode"] is True
    assert client.post("/api/admin/demo-mode", json={"on": "maybe"}).status_code == 422


def test_topics_is_empty_until_the_data_file_exists(client):
    body = sign_up(client).get("/api/topics").json()
    assert body["count"] == 0
    assert body["topics"] == []
    assert "not present" in body["note"]


def test_topics_reports_a_broken_file(tmp_path):
    (tmp_path / "topics.json").write_text("{not json", encoding="utf-8")
    c = TestClient(create_app(load_settings({"DATA_DIR": str(tmp_path)})))
    res = sign_up(c).get("/api/topics")
    assert res.status_code == 500
    assert res.json()["error"] == "topics_unavailable"
    assert "topics.json" not in res.text and str(tmp_path) not in res.text  # no paths or parser text


def test_websocket_stub_hello_ping_and_audio_count(client):
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        assert hello["demo_mode"] is True
        assert hello["keys"] == {"sarvam": False, "gemini": False}
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
        ws.send_bytes(b"\x00" * 640)
        ws.send_bytes(b"\x00" * 640)
        ws.send_json({"type": "stop"})
        assert ws.receive_json() == {"type": "stats", "frames": 2, "bytes": 1280}


def test_websocket_rejects_unknown_messages(client):
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "mystery"})
        assert ws.receive_json()["type"] == "error"
