"""REVIEW.md finding 6: a chat can name a client, so a draft made from a chat stays inside the patient lock, in a
folder whose name says nothing, until she keeps it. Made-up chats only."""

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app

ANSWER = {
    "answer": "Start **berberine** with meals [1].",
    "safety_note": "",
    "citations": [{"number": 1, "source": "A made-up page", "title": "A made-up page", "page": "", "section": "", "evidence": "", "url": "", "excerpt": "Berberine with meals."}],
}


@pytest.fixture
def client(settings, services):
    with TestClient(create_app(settings, services)) as c:
        c.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        yield c


def _draft(client, services) -> str:
    chat_id = services.chats.create("Jane Testperson berberine plan")
    services.chats.add_turn(chat_id, "A made-up question about Jane Testperson?", ANSWER)
    turn_id = services.chats.get(chat_id)["turns"][0]["id"]
    return client.post(f"/chats/{chat_id}/turns/{turn_id}/draft").json()["name"]


def _files(root) -> list[str]:
    return [str(p.relative_to(root)).lower() for p in root.rglob("*")]


def test_a_chat_made_draft_stays_inside_the_patient_lock(client, services, settings):
    name = _draft(client, services)
    folder = services.protocols.folder(name)
    assert settings.notes_dir in folder.parents
    assert sorted(_files(settings.protocols_dir)) == [".builds", ".drafts"]  # nothing of it outside the lock


def test_its_folder_name_says_nothing(client, services, settings):
    name = _draft(client, services)
    assert "jane" not in name and "testperson" not in name and "berberine" not in name
    assert not any("jane" in path or "testperson" in path for path in _files(settings.data_root) if "chats" not in path)
    assert services.protocols.get(name).title == "Jane Testperson berberine plan"  # she still sees its title


def test_she_can_read_keep_and_discard_it_like_any_draft(client, services, settings):
    kept, dropped = _draft(client, services), _draft(client, services)
    assert {p.name for p in services.protocols.drafts()} == {kept, dropped}
    assert client.get(f"/protocols/{kept}").status_code == 200
    services.protocols.keep(kept, accept_flags=True)  # her yes moves it into the library
    assert services.protocols.is_saved(kept) and not services.protocols.is_draft(kept)
    services.protocols.discard(dropped)
    assert services.protocols.drafts() == []
    assert not any(settings.notes_dir.joinpath(".drafts").iterdir())


def test_the_chat_model_cannot_save_a_draft_on_its_own(services, models):
    models.scripted_calls = [
        {"id": "1", "function": {"name": "fp_save", "arguments": '{"name": "Jane Testperson plan", "content": "- A claim"}'}}
    ]
    services.answerer.ask("Save this")
    assert "fp_save" not in [t["function"]["name"] for t in models.tool_lists[0]]
    assert services.protocols.drafts() == [] and services.protocols.list() == []
