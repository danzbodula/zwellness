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


def test_standard_cautions_fill_the_safety_note_once():
    from momllm.config import load_settings
    from momllm.core.answers import add_standard_cautions

    herbs = load_settings("dev").herb_cautions()
    note = add_standard_cautions("Culpeper recommends **sage** for memory [1].", "", herbs)
    assert "thujone" in note and note.count("\n") <= 3 and "General knowledge" in note
    already = "- **Dose limit**: thujone in large doses [2]"
    assert add_standard_cautions("Sage helps memory.", already, herbs).count("thujone") == 1
    assert add_standard_cautions("Rest and fluids.", "", herbs) == ""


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


def test_a_caution_about_something_else_is_dropped():
    from momllm.config import load_settings
    from momllm.core.answers import cautions_on_topic, unbold_sentences

    config = load_settings("dev").terms()
    answer = "Your sources give **0.2 mg/kg** a day [1].\n\nWatch out: **Dose limit**: alpha lipoic acid, no more than 300 mg [1]."
    assert "Watch out" not in cautions_on_topic(answer, "What's the dosage of ivermectin for covid?", config)
    kept = "Watch out: ivermectin interacts with warfarin [2]."
    assert cautions_on_topic(kept, "What's the dosage of ivermectin for covid?", config) == kept
    assert unbold_sentences("Dose limit**: do not exceed 300 mg") == "Dose limit: do not exceed 300 mg"
