"""Chats: kept inside patient-notes, named from the first question, and follow-ups see the earlier turns."""

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.core.chats import tidy_title


@pytest.fixture
def client(settings, services):
    with TestClient(create_app(settings, services)) as c:
        c.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        yield c


def test_chats_live_inside_the_locked_patient_folder(settings, services):
    assert settings.notes_dir in services.chats.path.parents


def test_chat_starts_named_and_answered(client, models):
    models.reply = "Chamomile actions"
    chat = client.post("/chats", json={"question": "What are chamomile's actions?"}).json()
    assert chat["title"] == "Chamomile actions"
    assert [t["question"] for t in chat["turns"]] == ["What are chamomile's actions?"]
    assert client.get("/chats").json()[0]["id"] == chat["id"]


def test_follow_up_sees_the_earlier_turn(client, models):
    chat = client.post("/chats", json={"question": "What does chamomile do for sleep?"}).json()
    models.chats.clear()
    chat = client.post(f"/chats/{chat['id']}/ask", json={"question": "And the dose?"}).json()
    assert len(chat["turns"]) == 2
    sent = " ".join(m["content"] for m in models.chats[-1] if isinstance(m.get("content"), str))
    assert "What does chamomile do for sleep?" in sent


def test_rename_and_delete(client):
    chat = client.post("/chats", json={"question": "Ashwagandha and thyroid"}).json()
    assert client.put(f"/chats/{chat['id']}", json={"title": "“thyroid notes.”"}).json()["title"] == "Thyroid notes"
    assert client.delete(f"/chats/{chat['id']}").status_code == 200
    assert client.get(f"/chats/{chat['id']}").status_code == 404


def test_chats_need_the_token_or_a_session(settings, services):
    with TestClient(create_app(settings, services)) as c:
        assert c.get("/chats").status_code == 401
        assert c.post("/chats", json={"question": "Hello"}).status_code == 401


def test_a_bad_title_falls_back_to_the_question(services, models):
    models.reply = "Here is a much longer reply that is clearly not a short name for anything at all"
    assert services.answerer.title("berberine with metformin safety") == "Berberine with metformin safety"


def test_titles_are_tidied():
    assert tidy_title('  "zinc for immunity."  ') == "Zinc for immunity"
    assert tidy_title("") == ""
