import json

from app.telemetry import log_turn


def test_log_turn_appends_one_json_line_per_call(tmp_path):
    log_dir = tmp_path / "logs"
    log_turn(log_dir, state="story", first_audio_ms=900)
    log_turn(log_dir, state="score", scored_ms=3100)
    lines = (log_dir / "sessions.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first, second = (json.loads(line) for line in lines)
    assert first["state"] == "story" and first["first_audio_ms"] == 900
    assert second["scored_ms"] == 3100
    assert "ts" in first
