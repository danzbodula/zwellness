"""Chats: kept inside patient-notes, named from the first question, and follow-ups see the earlier turns."""

import threading

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.core.chats import tidy_title
from momllm.core.errors import AppError


@pytest.fixture
def client(settings, services):
    with TestClient(create_app(settings, services)) as c:
        c.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        yield c


def test_chats_live_inside_the_locked_patient_folder(settings, services):
    assert settings.notes_dir in services.chats.path.parents


def settled(client, services, chat: dict) -> dict:
    """Waits for the background answer, then reads the chat as the app would."""
    services.jobs.wait_until_idle()
    return client.get(f"/chats/{chat['id']}").json()


@pytest.fixture
def held(services, monkeypatch):
    """Keeps every answer "still thinking" until the test releases it."""
    gate = threading.Event()
    real = services.answerer.ask

    def ask(question, history=None, step=None):
        assert gate.wait(10)
        return real(question, history, step)

    monkeypatch.setattr(services.answerer, "ask", ask)
    yield gate
    gate.set()
    services.jobs.wait_until_idle()


def test_a_question_is_saved_before_its_answer_is_written(client, services, held):
    chat = client.post("/chats", json={"question": "What are chamomile's actions?"}).json()
    assert chat["turns"] == [] and chat["working"] is True
    assert chat["title"] == "What are chamomile's actions"
    assert [(w["question"], w["state"]) for w in chat["pending"]] == [("What are chamomile's actions?", "working")]
    assert client.get("/chats").json()[0]["working"] is True

    held.set()
    done = settled(client, services, chat)
    assert [t["question"] for t in done["turns"]] == ["What are chamomile's actions?"]
    assert done["pending"] == [] and done["working"] is False
    assert client.get("/chats").json()[0]["working"] is False


def test_one_question_at_a_time_in_a_chat(client, held):
    chat = client.post("/chats", json={"question": "First question"}).json()
    second = client.post(f"/chats/{chat['id']}/ask", json={"question": "Second question"})
    assert second.status_code == 409
    assert "still working" in second.json()["detail"]


def test_a_chat_deleted_while_thinking_stays_deleted(client, services, held):
    chat = client.post("/chats", json={"question": "Soon deleted"}).json()
    assert client.delete(f"/chats/{chat['id']}").status_code == 200
    held.set()
    services.jobs.wait_until_idle()
    assert client.get(f"/chats/{chat['id']}").status_code == 404
    assert client.get("/chats").json() == []


def test_a_restart_shows_the_answer_as_interrupted_and_it_can_be_retried(client, services):
    chat_id = services.chats.create("A chat")
    services.chats.start_turn(chat_id, "A question cut short", "sources")
    services.chats.interrupt_all()
    stopped = client.get(f"/chats/{chat_id}").json()
    assert stopped["pending"][0]["state"] == "interrupted" and stopped["working"] is False

    again = client.post(f"/chats/{chat_id}/retry").json()
    assert again["working"] is True
    done = settled(client, services, again)
    assert [t["question"] for t in done["turns"]] == ["A question cut short"] and done["pending"] == []


def test_nothing_to_retry_is_refused(client, services):
    assert client.post(f"/chats/{services.chats.create('A chat')}/retry").status_code == 409


def test_a_plain_error_is_shown_and_a_new_question_replaces_it(client, services, monkeypatch):
    def fail(question, history=None, step=None):
        raise AppError("The model isn't running.")

    monkeypatch.setattr(services.answerer, "ask", fail)
    chat = settled(client, services, client.post("/chats", json={"question": "A question"}).json())
    assert (chat["pending"][0]["state"], chat["pending"][0]["error"]) == ("failed", "The model isn't running.")

    monkeypatch.undo()
    next_one = client.post(f"/chats/{chat['id']}/ask", json={"question": "Another question"}).json()
    assert [w["question"] for w in next_one["pending"]] == ["Another question"]
    services.jobs.wait_until_idle()


def test_an_unexpected_error_never_shows_its_text(client, services, monkeypatch):
    def crash(question, history=None, step=None):
        raise ValueError("Jane Testperson's ferritin")

    monkeypatch.setattr(services.answerer, "ask", crash)
    chat = settled(client, services, client.post("/chats", json={"question": "A question"}).json())
    assert chat["pending"][0]["state"] == "failed"
    assert "Jane" not in chat["pending"][0]["error"]


def test_chat_starts_named_and_answered(client, services, models):
    models.reply = "Chamomile actions"
    chat = settled(client, services, client.post("/chats", json={"question": "What are chamomile's actions?"}).json())
    assert chat["title"] == "Chamomile actions"
    assert [t["question"] for t in chat["turns"]] == ["What are chamomile's actions?"]
    assert client.get("/chats").json()[0]["id"] == chat["id"]


def test_follow_up_sees_the_earlier_turn(client, services, models):
    chat = settled(client, services, client.post("/chats", json={"question": "What does chamomile do for sleep?"}).json())
    models.chats.clear()
    chat = settled(client, services, client.post(f"/chats/{chat['id']}/ask", json={"question": "And the dose?"}).json())
    assert len(chat["turns"]) == 2
    sent = " ".join(m["content"] for m in models.chats[-1] if isinstance(m.get("content"), str))
    assert "What does chamomile do for sleep?" in sent


def test_rename_and_delete(client, services):
    chat = settled(client, services, client.post("/chats", json={"question": "Ashwagandha and thyroid"}).json())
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


@pytest.mark.parametrize(
    "said, kept",
    [
        ("Remember that berberine should always be taken with meals", "berberine should always be taken with meals"),
        ("Remember this: start quercetin low", "start quercetin low"),
        ("Correction: licorice raises blood pressure", "licorice raises blood pressure"),
        ("From now on, use glycerites for children", "From now on, use glycerites for children"),
    ],
)
def test_chat_can_teach_a_correction(services, models, said, kept):
    answer = services.answerer.ask(said)
    assert answer["remembered"]
    assert services.memory.list()[-1]["correct"] == kept
    assert models.chats == []  # nothing was asked of the model


def test_a_question_about_remembering_is_still_a_question(services, models):
    answer = services.answerer.ask("Do you remember the chamomile dose?")
    assert "remembered" not in answer


def test_each_kind_of_question_gets_its_layout_hint():
    from momllm.core.answers import question_hint

    assert "table with one column for each" in question_hint("How can I differentiate between POTS and low ferritin?")
    assert "names the interaction" in question_hint("Is berberine safe alongside metformin?")
    assert "No steps" in question_hint("What did Culpeper recommend sage for?")
    assert "functional range" in question_hint("What does a fasting insulin of 14 tell me?")
    assert "TCM" in question_hint("Which TCM pattern fits fatigue after meals?")
    assert "energetics first" in question_hint("What are chamomile's actions and energetics?")
    assert "what to avoid" in question_hint("Which herbs should I avoid in pregnancy?")
    assert "Best picture" in question_hint("Which herbs help with sleep?")
    assert question_hint("Hello there") == ""


def test_filler_closers_and_empty_cautions_are_dropped():
    from momllm.core.answers import split_safety_note

    reply = (
        "**Spleen qi deficiency** fits best [1].\n\nA practitioner would weigh the tongue next.\n\n"
        "**Safety and evidence**\n- **Licorice**: raises blood pressure [2]\n- No herbs were suggested in the passages."
    )
    answer, note = split_safety_note(reply)
    assert answer == "**Spleen qi deficiency** fits best [1]."
    assert note == "- **Licorice**: raises blood pressure [2]"


def test_bold_pairs_stay_within_a_sentence_and_a_cell():
    from momllm.core.answers import unbold_sentences

    text = "**Adrenal fatigue** isn't a diagnosis, but a healthy **HPA axis** is the goal."
    assert unbold_sentences(text) == text  # the closing ** after "fatigue" isn't joined to the next opening one
    long = "**This whole sentence is in bold and it runs on for far too many words.** Then more."
    assert unbold_sentences(long) == "This whole sentence is in bold and it runs on for far too many words. Then more."
    row = "| **Key test** | **Stand test** | **Ferritin** |"
    assert unbold_sentences(row) == row


def test_a_watch_out_without_a_harm_becomes_plain_text():
    from momllm.core.answers import soften_watch_out

    assert soften_watch_out("Watch out: ashwagandha works best taken in the evening.") == (
        "ashwagandha works best taken in the evening."
    )
    kept = "Watch out: berberine adds to metformin, so check glucose."
    assert soften_watch_out(kept) == kept


def test_off_subject_passages_are_dropped_from_answers():
    from momllm.core.library import Passage
    from momllm.core.tools import about_the_subject

    def passage(text: str, subject: float) -> Passage:
        return Passage(title="Made up", page="", section="", text=text, similarity=1.0, subject=subject)

    kept = about_the_subject([passage("Sage for memory", 1.0), passage("Motherwort", 0.0), passage("Sage tea", 0.5)])
    assert [p.text for p in kept] == ["Sage for memory", "Sage tea"]


def test_a_question_about_her_protocol_opens_it(services, models):
    from momllm.core.protocols import Claim, Protocol, Section

    services.protocols.save_draft(Protocol(name="mast-cell", title="Mast Cell", topic="mast cell activation",
                                           sections=[Section(heading="Root causes", claims=[Claim(text="A made-up point")])]))  # fmt: skip
    services.protocols.keep("mast-cell", accept_flags=True)
    answer = services.answerer.ask("What's in my saved mast cell activation protocol?")
    assert "fp_protocols" in answer["tools_called"]
    assert "<protocol>" in models.chats[-1][-1]["content"]


def test_a_stray_bold_marker_is_tidied():
    from momllm.core.answers import unbold_sentences

    assert unbold_sentences("Dose limit**: do not exceed 300 mg") == "Dose limit: do not exceed 300 mg"


def test_a_softened_caution_keeps_its_bold_words_whole():
    from momllm.core.answers import soften_watch_out

    assert soften_watch_out("Watch out: **Ferritin** rises with inflammation.") == "**Ferritin** rises with inflammation."
    assert soften_watch_out("**Watch out:** **Fiber** can irritate bowels.") == "**Fiber** can irritate bowels."
    kept = "**Watch out**: **Berberine** adds to metformin."
    assert soften_watch_out(kept) == kept


def test_bold_stays_only_where_it_guides_the_eye():
    from momllm.core.formatting import thin_bold

    text = (
        "Use **ashwagandha** for **sleep** and **cortisol** and **stress** [1].\n\n"
        "1. **Initiate** a liquid phase with **broth** and **teas** [2].\n"
        "| **Sleep** | Improves **sleep quality** [1] | **Yes** |"
    )
    out = thin_bold(text)
    assert out.split("\n")[0] == "Use **ashwagandha** for **sleep** and cortisol and stress [1]."
    assert "**Initiate** a liquid phase with broth and teas" in out
    assert out.split("\n")[-1] == "| **Sleep** | Improves sleep quality [1] | Yes |"


def test_lab_values_are_compared_in_code():
    from momllm.config import load_settings
    from momllm.core.answers import functional_ranges_for

    text = functional_ranges_for("Ferritin 22 and TSH 3.1 in a tired client", load_settings("dev").functional_ranges())
    assert "Ferritin 22: BELOW" in text and "TSH 3.1: ABOVE" in text and "client's" in text


def test_a_marker_named_without_a_value_brings_no_ranges():
    from momllm.config import load_settings
    from momllm.core.answers import functional_ranges_for

    assert functional_ranges_for("What's a typical dose of berberine for insulin resistance?", load_settings("dev").functional_ranges()) == ""
