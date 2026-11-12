"""The chat shows the real steps of an answer while she waits: reported by the code doing the work, in order, in
plain words, and never holding what she asked. Made-up questions only."""

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.core.progress import StepLog


@pytest.fixture
def client(settings, services):
    with TestClient(create_app(settings, services)) as c:
        c.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        yield c


def test_steps_are_kept_in_order_and_the_same_step_once():
    log = StepLog()
    for text in ["Searching your books and saved pages", "Writing the answer", "Writing the answer"]:
        log.add("t-1", text)
    assert [s["text"] for s in log.get("t-1")] == ["Searching your books and saved pages", "Writing the answer"]
    assert all(s["at"] for s in log.get("t-1"))
    log.clear("t-1")
    assert log.get("t-1") == []


def test_an_answer_reports_each_step_as_it_starts_it(services, models, tmp_path):
    page = tmp_path / "valerian.txt"
    page.write_text("Valerian root calms a restless mind before sleep. Valerian 300 mg at night is a usual dose.", encoding="utf-8")
    services.library.add_book(page, shelf="Supplements", label="other")
    models.reply = "Valerian 300 mg at night [1]."
    steps: list[str] = []
    services.answerer.ask("Valerian root restless mind sleep", step=steps.append)
    assert steps[0] == "Searching your books and saved pages"
    assert steps[1].startswith("Reading ") and steps[1].endswith(" from your library")
    assert steps[-2:] == ["Writing the answer", "Checking each dose against its source"]


def test_a_question_her_library_does_not_cover_says_so_in_its_steps(services):
    steps: list[str] = []
    services.answerer.ask("zzyzx quillfeather", step=steps.append)
    assert "Nothing in your library covers this" in steps


def test_a_correction_she_taught_shows_as_a_step(services, models):
    services.memory.add(correct="Start NAC at 600 mg once a day", topic="NAC")
    steps: list[str] = []
    services.answerer.ask("What dose of NAC for PCOS?", step=steps.append)
    assert "Keeping to your correction" in steps


def test_no_step_holds_what_she_asked(services):
    steps: list[str] = []
    services.answerer.ask("Is kava safe for Jane Testperson with a ferritin of 18?", step=steps.append)
    joined = " ".join(steps).lower()
    assert not any(word in joined for word in ("kava", "jane", "testperson", "ferritin", "18"))


def test_the_chat_shows_its_steps_while_it_works_and_drops_them_when_done(client, services):
    chat_id = services.chats.create("A made-up chat")
    turn_id = services.chats.start_turn(chat_id, "A made-up question", "sources")
    services.steps.add(turn_id, "Searching your books and saved pages")
    services.steps.add(turn_id, "Writing the answer")
    waiting = client.get(f"/chats/{chat_id}").json()["pending"][0]
    assert [s["text"] for s in waiting["steps"]] == ["Searching your books and saved pages", "Writing the answer"]

    started = client.post("/chats", json={"question": "Another made-up question"}).json()
    services.jobs.wait_until_idle()
    done = client.get(f"/chats/{started['id']}").json()
    assert done["turns"] and not done["pending"]
    assert list(services.steps._steps) == [turn_id]  # nothing is kept for the answer that was written
