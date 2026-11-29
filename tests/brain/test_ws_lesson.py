"""The lesson messages on the real /ws socket (keyless app, structural fixture packs)."""

import json

from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app

from .conftest import standard_packs, write_library


def recv_until(ws, kind, limit=300):
    seen = []
    for _ in range(limit):
        msg = ws.receive()
        if msg.get("text") is None:
            continue
        data = json.loads(msg["text"])
        seen.append(data)
        if data.get("type") == kind:
            return data, seen
    raise AssertionError(f"no {kind} in {[m.get('type') for m in seen]}")


def app_client(tmp_path):
    data = write_library(tmp_path / "data", standard_packs())
    settings = load_settings({"DATA_DIR": str(data), "LOG_DIR": str(tmp_path / "logs"),
                              "DB_PATH": str(tmp_path / "app.db")})
    return TestClient(create_app(settings))


def test_lesson_start_without_stt_shows_cards_and_retry_then_stops(tmp_path):
    with app_client(tmp_path).websocket_connect("/ws") as ws:
        ws.receive_json()  # hello
        ws.send_json({"type": "lesson.start",
                      "profile": {"display_name": "Student", "class": 8, "medium": "tamil"}})
        state, _ = recv_until(ws, "lesson.state")
        assert state["step"] == "topic"
        down, seen = recv_until(ws, "lesson.stt_down")
        assert down["retry"] is True and len(down["cards"]) == 3
        assert all(c["class"] == 8 for c in down["cards"])
        ws.send_json({"type": "lesson.stop"})
        done, _ = recv_until(ws, "lesson.done")
        assert done["stopped"] == "client" and done["saved"] is False


def test_second_start_while_running_is_an_error(tmp_path):
    with app_client(tmp_path).websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "lesson.start"})
        recv_until(ws, "lesson.stt_down")
        ws.send_json({"type": "lesson.start"})
        for _ in range(50):
            err, _ = recv_until(ws, "error")
            if err["code"] == "lesson_running":
                break
        assert err["code"] == "lesson_running"
        ws.send_json({"type": "lesson.stop"})
        recv_until(ws, "lesson.done")


def test_control_without_a_lesson_is_an_error(tmp_path):
    with app_client(tmp_path).websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "lesson.resume"})
        err = ws.receive_json()
        assert err["code"] == "no_lesson"
        ws.send_json({"type": "lesson.nope"})
        assert ws.receive_json()["code"] == "unknown_type"
