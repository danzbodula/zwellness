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

    def ask(question, history=None):
        assert gate.wait(10)
        return real(question, history)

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
    def fail(question, history=None):
        raise AppError("The model isn't running.")

    monkeypatch.setattr(services.answerer, "ask", fail)
    chat = settled(client, services, client.post("/chats", json={"question": "A question"}).json())
    assert (chat["pending"][0]["state"], chat["pending"][0]["error"]) == ("failed", "The model isn't running.")

    monkeypatch.undo()
    next_one = client.post(f"/chats/{chat['id']}/ask", json={"question": "Another question"}).json()
    assert [w["question"] for w in next_one["pending"]] == ["Another question"]
    services.jobs.wait_until_idle()


def test_an_unexpected_error_never_shows_its_text(client, services, monkeypatch):
    def crash(question, history=None):
        raise ValueError("Jane Testperson's ferritin")

    monkeypatch.setattr(services.answerer, "ask", crash)
    chat = settled(client, services, client.post("/chats", json={"question": "A question"}).json())
    assert chat["pending"][0]["state"] == "failed"
    assert "Jane" not in chat["pending"][0]["error"]


CITED = {"answer": "Lemon balm calms the nerves at night [1].", "citations": [{"number": 1}]}


def test_the_rating_stays_off_until_it_is_turned_on(client, services, monkeypatch):
    monkeypatch.setattr(services.answerer, "ask", lambda q, history=None: dict(CITED))
    chat = settled(client, services, client.post("/chats", json={"question": "Lemon balm?"}).json())
    assert "vetting" not in chat["turns"][0]["answer"]


def test_a_cited_answer_is_checked_after_it_appears(client, services, monkeypatch):
    monkeypatch.setattr(services.vetter.rules, "enabled", True)
    monkeypatch.setattr(services.answerer, "ask", lambda q, history=None: dict(CITED))
    monkeypatch.setattr(services.vetter, "vet", lambda answer, question="": {"state": "done", "summary": {}, "statements": []})
    chat = settled(client, services, client.post("/chats", json={"question": "Lemon balm?"}).json())
    assert chat["turns"][0]["answer"]["vetting"]["state"] == "done" and chat["checking"] is False


def test_an_uncited_answer_has_nothing_to_check(client, services, monkeypatch):
    monkeypatch.setattr(services.answerer, "ask", lambda q, history=None: {"answer": "General.", "citations": []})
    chat = settled(client, services, client.post("/chats", json={"question": "Lemon balm?"}).json())
    assert "vetting" not in chat["turns"][0]["answer"]


def test_a_failed_check_never_loses_the_answer_and_can_be_run_again(client, services, monkeypatch):
    monkeypatch.setattr(services.vetter.rules, "enabled", True)
    monkeypatch.setattr(services.answerer, "ask", lambda q, history=None: dict(CITED))

    def crash(answer, question=""):
        raise ValueError("no")

    monkeypatch.setattr(services.vetter, "vet", crash)
    chat = settled(client, services, client.post("/chats", json={"question": "Lemon balm?"}).json())
    assert chat["turns"][0]["answer"]["answer"] == CITED["answer"]
    assert chat["turns"][0]["answer"]["vetting"] == {"state": "failed"}

    monkeypatch.setattr(services.vetter, "vet", lambda answer, question="": {"state": "done"})
    client.post(f"/chats/{chat['id']}/turns/{chat['turns'][0]['id']}/vet")
    assert settled(client, services, chat)["turns"][0]["answer"]["vetting"] == {"state": "done"}


def test_a_restart_stops_a_running_check_cleanly(client, services):
    chat_id = services.chats.create("A chat")
    turn = services.chats.add_turn(chat_id, "A question", {"answer": "x", "vetting": {"state": "working"}})
    assert client.get(f"/chats/{chat_id}").json()["checking"] is True
    services.chats.interrupt_all()
    stored = client.get(f"/chats/{chat_id}").json()
    assert stored["checking"] is False and stored["turns"][0]["id"] == turn["id"]
    assert stored["turns"][0]["answer"]["vetting"] == {"state": "interrupted"}


def test_the_provider_sets_a_sites_level_but_not_a_contested_ones(client):
    listed = client.put("/sources", json={"level_site": "www.webmd.com", "level": "reliable"}).json()
    row = next(s for s in listed["sites"] if s["name"] == "www.webmd.com")
    assert (row["level"], row["level_set"]) == ("reliable", True)
    assert client.put("/sources", json={"level_site": "www.mercola.com", "level": "reliable"}).status_code == 409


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


def test_standard_cautions_fill_the_safety_note_once():
    from momllm.config import load_settings
    from momllm.core.safety import fit_safety_note

    herbs = load_settings("dev").herb_cautions()
    note = fit_safety_note("Culpeper recommends **sage** for memory [1].", "", herbs)
    assert "thujone" in note and note.count("\n") <= 3 and "General knowledge" in note
    already = "- **Dose limit**: thujone in large doses [2]"
    assert fit_safety_note("Sage helps memory.", already, herbs).count("thujone") == 1
    assert fit_safety_note("Rest and fluids.", "", herbs) == ""


def test_one_herbs_caution_does_not_cover_anothers():
    from momllm.config import load_settings
    from momllm.core.safety import fit_safety_note

    herbs = load_settings("dev").herb_cautions()
    answer = "Options are **5-HTP** [1] or **St John's wort** [2]."
    note = "- **Interaction**: 5-HTP risks serotonin syndrome with SSRIs [1]."
    out = fit_safety_note(answer, note, herbs)
    assert "(St John's wort)" in out and "serotonin syndrome risk" in out


def test_a_model_caution_keeps_its_place_and_its_kind():
    from momllm.config import load_settings
    from momllm.core.safety import fit_safety_note

    herbs = load_settings("dev").herb_cautions()
    answer = "Use berberine, chamomile, valerian, kava and ginkgo."
    cited = "- **Dose limit**: keep under the amount in the monograph [2]."
    out = fit_safety_note(answer, cited, herbs)
    assert cited in out and out.count("\n") == 3  # her cited caution survives four standard ones
    assert "Serotonin" in fit_safety_note("Use a nervine.", "- Serotonin syndrome with SSRIs [1].", herbs)


def test_a_note_keeps_real_cautions_and_drops_filler():
    from momllm.config import load_settings
    from momllm.core.safety import fit_safety_note

    herbs = load_settings("dev").herb_cautions()
    answer = "Use **ashwagandha** at night [1]."
    assert "No passage" not in fit_safety_note(answer, "- **Ashwagandha**: **Dose limit**: No passage specifies a maximum safe dose.", herbs)
    assert "Evidence" not in fit_safety_note("Check TSH.", "- **TSH**: **Evidence**: raised TSH carries risks [4].", herbs)
    black_seed = "Black seed oil, 1 teaspoon [1]."
    note = fit_safety_note(black_seed, "- **Interaction**: Adds to blood-pressure and blood-sugar medications [1].", herbs)
    assert "medicines." not in note  # the standard bullet saying the same is not added


def test_search_mode_only_takes_doses_for_what_the_question_names():
    from momllm.config import load_settings
    from momllm.core.reference import reference_passages

    entries, label = load_settings("dev").reference()
    assert not reference_passages("Holistic approaches for mast cell activation syndrome", entries, label, by_condition=False)
    assert reference_passages("What dose of quercetin?", entries, label, by_condition=False)


def test_reference_matches_whole_words_and_plurals():
    from momllm.config import load_settings
    from momllm.core.reference import reference_passages

    entries, label = load_settings("dev").reference()
    names = lambda q: [p.section for p in reference_passages(q, entries, label)]  # noqa: E731
    assert "Omega-3" not in names("Ayurvedic support for rasa dhatu")
    assert "Avipattikar" not in names("What dose of folic acid?")
    assert names("Natural options for hot flashes in menopausal women?")
    assert names("Give me a gut-healing protocol")
    assert not any(n == "Gui Pi Tang" for n in names("Insomnia in a client with kidney disease"))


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


def test_professional_guidance_isnt_a_caution():
    from momllm.core.hedging import drop_gatekeeping

    note = "- **Anti-microbials**: Use only under professional guidance to manage yeast load [7].\n- **Interaction**: adds to warfarin [2]."
    assert drop_gatekeeping(note) == "- **Interaction**: adds to warfarin [2]."


def test_a_named_herb_brings_its_reference_dose_as_a_source(services, models):
    models.reply = "**500 mg** two to three times a day with meals [1]."
    answer = services.answerer.ask("What's a typical dose of berberine for insulin resistance?")
    prompt = models.chats[-1][-1]["content"]
    assert "Berberine. Usual dose: 500 mg two to three times a day" in prompt
    assert answer["citations"][0]["title"] == "Berberine (Z Wellness reference)"
    assert "awaiting her review" in answer["citations"][0]["evidence"]


def test_lab_values_are_compared_in_code():
    from momllm.config import load_settings
    from momllm.core.answers import functional_ranges_for

    text = functional_ranges_for("Ferritin 22 and TSH 3.1 in a tired client", load_settings("dev").functional_ranges())
    assert "Ferritin 22: BELOW" in text and "TSH 3.1: ABOVE" in text and "client's" in text


def test_a_marker_named_without_a_value_brings_no_ranges():
    from momllm.config import load_settings
    from momllm.core.answers import functional_ranges_for

    assert functional_ranges_for("What's a typical dose of berberine for insulin resistance?", load_settings("dev").functional_ranges()) == ""


def test_the_safety_note_is_about_what_the_answer_recommends():
    from momllm.config import load_settings
    from momllm.core.safety import fit_safety_note

    settings = load_settings("dev")
    herbs, known = settings.herb_cautions(), settings.reference()[0]
    answer = "For Kidney Yin deficiency, **Zhi Bai Di Huang Wan** fits [1]. Add **berberine** for blood sugar [2]."
    note = (
        "- **Contraindication**: Black cohosh is contraindicated in pregnancy [3].\n"
        "- **Evidence**: Studies show excellent tolerability [2].\n"
        "- **Dose limit**: Berberine is used at 500 mg twice a day [2]."
    )
    out = fit_safety_note(answer, note, herbs, known)
    assert "Black cohosh" not in out and "Evidence" not in out and "500 mg twice a day" not in out
    assert "(Berberine)" in out and out.count("\n") <= 3


def test_an_empty_note_gets_the_cautions_of_what_it_recommends():
    from momllm.config import load_settings
    from momllm.core.safety import fit_safety_note

    settings = load_settings("dev")
    out = fit_safety_note("Take **St John's wort** in the morning [1].", "", settings.herb_cautions(), settings.reference()[0])
    assert "serotonin syndrome" in out
