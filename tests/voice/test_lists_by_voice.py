"""The student's lists by voice and by tap: create, read, change, remove; the page hears at once."""

from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from app.voice.tools import Tools
from tests.helpers import sign_up

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def settings(tmp_path):
    return load_settings({"DB_PATH": str(tmp_path / "state" / "app.db"), "LOG_DIR": str(tmp_path / "logs")})


def signed(settings):
    client = sign_up(TestClient(create_app(settings)))
    me = client.get("/api/me").json()
    return client, NS(id=me["id"], klass=9, medium="english", display_name="Kavya", talk_language="tanglish")


def kinds(events):
    return [k for e in events if e["type"] == "data.changed" for k in e["kinds"]]


def test_to_dos_by_voice_are_added_changed_ticked_and_removed(settings):
    client, kid = signed(settings)
    tools = Tools(settings, kid)
    added = tools.call("add_todo", {"title": "Maths test", "kind": "exam", "due": "2099-01-02", "subject": "maths"})
    events = tools.take_events()
    assert added["added"] and kinds(events) == ["todos"]
    chip = next(e["item"] for e in events if e["type"] == "data.added")
    assert chip == {"kind": "todo", "id": added["id"], "title": "Maths test", "due": "2099-01-02", "todo_kind": "exam"}
    again = tools.call("add_todo", {"title": "maths  test", "kind": "exam", "due": "2099-01-02"})
    assert again["added"] is False and again["id"] == added["id"] and tools.take_events() == []
    out = tools.call("update_todo", {"todo_id": added["id"], "title": "Maths unit test", "due": "2099-01-05", "done": True})
    assert out == {"changed": True, "id": added["id"], "title": "Maths unit test", "due": "2099-01-05", "done": True}
    assert tools.call("update_todo", {"todo_id": added["id"], "done": False})["done"] is False
    assert tools.call("tick_todo", {"todo_id": added["id"]})["done"] is True
    assert kinds(tools.take_events()) == ["todos", "todos", "todos"]
    assert tools.call("delete_todo", {"todo_id": added["id"]}) == {"deleted": True, "id": added["id"]}
    assert tools.call("delete_todo", {"todo_id": added["id"]})["deleted"] is False
    assert client.get("/api/todos?days=62&from=2099-01-01").json()["items"] == []


def test_notes_by_voice_are_saved_read_changed_and_removed(settings):
    client, kid = signed(settings)
    tools = Tools(settings, kid)
    assert tools.call("save_note", {"title": "Pressure", "text": "Force on one unit of area."})["saved"]
    events = tools.take_events()
    note_id = tools.call("list_notes", {"about": "pressure"})["notes"][0]["id"]
    assert next(e["item"] for e in events if e["type"] == "data.added") == {"kind": "note", "id": note_id, "title": "Pressure"}
    assert tools.call("update_note", {"note_id": note_id, "text": "Force divided by area."})["changed"]
    assert client.get("/api/notes").json()["notes"][0]["text"] == "Force divided by area."
    assert tools.call("delete_note", {"note_id": note_id})["deleted"]
    assert client.get("/api/notes").json()["notes"] == [] and kinds(tools.take_events()) == ["notes", "notes"]


def test_the_name_changes_by_voice_and_in_settings(settings):
    client, kid = signed(settings)
    tools = Tools(settings, kid)
    assert tools.call("rename_assistant", {"name": "Chitti"})["ok"] and kinds(tools.take_events()) == ["profile"]
    assert client.get("/api/me").json()["assistant_name"] == "Chitti"
    patched = client.patch("/api/me", json={"assistant_name": "  Meena Akka "}, headers=ORIGIN)
    assert patched.json()["assistant_name"] == "Meena Akka"
    assert client.patch("/api/me", json={"assistant_name": "செல்லம்"}, headers=ORIGIN).json()["assistant_name"] == "செல்லம்"
    assert client.patch("/api/me", json={"assistant_name": "<b>1</b>"}, headers=ORIGIN).status_code == 422
    assert client.patch("/api/me", json={"assistant_name": ""}, headers=ORIGIN).json()["assistant_name"] == "Thunai"


def test_to_dos_and_notes_by_tap_carry_a_subject_and_can_be_edited(settings):
    client, _kid = signed(settings)
    todo = client.post("/api/todos", json={"kind": "homework", "title": "Sums", "due": "2099-01-02", "subject": "maths"},
                       headers=ORIGIN).json()
    assert todo["subject"] == "maths"
    changed = client.patch(f"/api/todos/{todo['id']}", json={"title": "Ten sums", "due": "2099-01-03", "subject": "science"},
                           headers=ORIGIN).json()
    assert (changed["title"], changed["due"], changed["subject"]) == ("Ten sums", "2099-01-03", "science")
    assert client.patch(f"/api/todos/{todo['id']}", json={"subject": "magic"}, headers=ORIGIN).status_code == 422
    note = client.post("/api/notes", json={"title": "Light", "text": "Travels straight.", "source": "own"}, headers=ORIGIN).json()
    edited = client.patch(f"/api/notes/{note['id']}", json={"title": "Light rays", "text": "Straight lines."}, headers=ORIGIN)
    assert (edited.json()["title"], edited.json()["text"]) == ("Light rays", "Straight lines.")
    assert client.patch(f"/api/notes/{note['id']}", json={"text": ""}, headers=ORIGIN).status_code == 422
    assert client.patch("/api/notes/999999", json={"title": "x"}, headers=ORIGIN).status_code == 404
