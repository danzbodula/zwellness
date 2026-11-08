import json

import pytest

from conftest import make_pdf, make_settings
from momllm.core.errors import NotAllowed
from momllm.core.labs import position, value_in_source
from momllm.core.protocols import Protocol
from momllm.core.services import build_services

LABS = "Ferritin 18 ng/mL (30-300)\nTSH 2.1 mIU/L (0.4-4.0)\nFake Testperson"


@pytest.mark.parametrize(
    "value, reference, expected",
    [
        ("18", "30-300", "low"),
        ("350", "30-300", "high"),
        ("120", "30-300", "in range"),
        ("6.1", "<5.7", "high"),
        ("5.2", "<5.7", "in range"),
        ("20", ">30", "low"),
        ("positive", "negative", ""),
        ("1,200", "100-900", "high"),
        ("19", "(2-20)", "in range"),
        ("104", "(70-99)", "high"),
        ("180", "(<150)", "high"),
        ("38", "(>40)", "low"),
        ("24", "reference 30-100", "low"),
    ],
)
def test_position_is_worked_out_in_code(value, reference, expected):
    assert position(value, reference) == expected


def test_value_must_match_the_whole_number():
    assert value_in_source("18", "Ferritin 18 ng/mL")
    assert not value_in_source("8", "Ferritin 18 ng/mL")
    assert not value_in_source("1.8", "Ferritin 18 ng/mL")


def test_extracted_values_are_checked_against_the_source(services, models):
    models.lab_reply = json.dumps([{"name": "Ferritin", "value": "81", "unit": "ng/mL", "reference_range": "30-300"}])
    record = services.labs.submit(text=LABS)
    assert record.values[0].in_source is False
    with pytest.raises(NotAllowed):
        services.labs.review(record.id)


def test_labs_are_refused_before_hardening(tmp_path, models):
    services = build_services(make_settings(tmp_path, hardening_passed=False), models)
    with pytest.raises(NotAllowed):
        services.labs.submit(text=LABS)


def test_unreviewed_labs_cannot_be_interpreted(services, models):
    record = services.labs.submit(text=LABS)
    with pytest.raises(NotAllowed):
        services.labs.interpret(record.id)
    assert models.tool_lists == []


def test_interpretation_from_shelves_with_citations(services, models, tmp_path):
    book = tmp_path / "book.pdf"
    make_pdf(book, ["Ferritin TSH low iron stores respond to nettle and molasses"], first_label=9)
    services.library.add_book(book)
    record = services.labs.submit(text=LABS, context="Tired after meals")
    services.labs.review(record.id)
    models.reply = "Pattern of low iron stores.\n\n- Consider nettle [1].\n\n**Safety and evidence**\nA note."
    done = services.labs.interpret(record.id)
    assert done.status == "interpreted"
    assert done.citations[0]["page"] == "9"
    assert done.safety_note.endswith("A note.")
    assert "Ferritin: 18 ng/mL" in models.chats[-1][-1]["content"]


def test_each_abnormal_marker_gets_its_own_search(services, models, tmp_path):
    book = tmp_path / "book.pdf"
    make_pdf(book, ["Ferritin low iron stores respond to nettle"], first_label=9)
    services.library.add_book(book)
    record = services.labs.submit(text=LABS)
    services.labs.review(record.id)
    models.reply = "- Consider nettle [1]."
    done = services.labs.interpret(record.id)
    assert done.citations and done.notice == ""


def test_no_invented_citations_when_nothing_is_covered(services, models):
    record = services.labs.submit(text=LABS)
    services.labs.review(record.id)
    models.reply = "- Support iron stores [1]."
    done = services.labs.interpret(record.id)
    assert done.notice
    assert "[1]" not in done.interpretation


def test_saved_protocols_inform_interpretation(services, models):
    services.protocols.save_draft(Protocol(name="ferritin", title="Ferritin support", topic="ferritin"))
    services.protocols.keep("ferritin")
    record = services.labs.submit(text=LABS)
    services.labs.review(record.id)
    services.labs.interpret(record.id)
    assert "Protocol: Ferritin support" in models.chats[-1][-1]["content"]


def test_lab_interpretation_has_no_save_tool(services, models):
    record = services.labs.submit(text=LABS)
    services.labs.review(record.id)
    services.labs.interpret(record.id)
    names = {t["function"]["name"] for t in models.tool_lists[-1]}
    assert names == {"fp_search", "fp_protocols", "fp_protocol"}


def test_lab_interpretation_never_reaches_research(services, models, research):
    record = services.labs.submit(text=LABS)
    services.labs.review(record.id)
    models.scripted_calls = [
        {"id": "1", "function": {"name": "fp_protocol", "arguments": '{"query": "low ferritin herbs"}'}}
    ]
    done = services.labs.interpret(record.id)
    assert done.research_suggestions == ["low ferritin herbs"]
    assert research.requests == []


def test_scanned_lab_pdf_is_refused(services, tmp_path):
    path = tmp_path / "labs.pdf"
    make_pdf(path, [""])
    with pytest.raises(NotAllowed):
        services.labs.submit(path=str(path))


def test_labs_are_stored_inside_the_patient_lock(services):
    record = services.labs.submit(text=LABS)
    folder = services.settings.labs_dir / record.id
    assert folder.is_relative_to(services.settings.notes_dir)


def test_her_edited_values_replace_extraction(services, models):
    models.lab_reply = json.dumps([{"name": "Ferritin", "value": "81", "unit": "", "reference_range": "30-300"}])
    record = services.labs.submit(text=LABS)
    done = services.labs.review(record.id, [{"name": "Ferritin", "value": "18", "reference_range": "30-300"}])
    assert done.values[0].position == "low"


def test_correction_changes_the_next_answer(services, models):
    services.memory.add(correct="Never suggest kava with sertraline", wrong="Kava is fine", topic="kava anxiety")
    result = services.answerer.ask("Is kava useful for anxiety")
    system = models.chats[-1][0]["content"]
    assert "Never suggest kava with sertraline" in system
    assert result["corrections_applied"]


def test_topic_correction_stays_on_its_topic(services):
    services.memory.add(correct="Always start quercetin low and build up slowly", topic="quercetin mast cell")
    assert services.memory.relevant("insulin resistance Herbs and supplements") == []
    assert services.memory.relevant("quercetin dosing")


def test_generic_words_alone_dont_trigger_a_correction(services):
    services.memory.add(correct="Start herbs low and build up slowly with sensitive patients")
    assert services.memory.relevant("insulin resistance herbs and supplements") == []


def test_unrelated_correction_is_not_applied(services, models):
    services.memory.add(correct="Prefer cold infusions", topic="marshmallow root")
    assert services.answerer.ask("Zzz qqq xxx")["corrections_applied"] == []


def test_deleted_correction_stops_applying(services, models):
    item = services.memory.add(correct="Prefer cold infusions", topic="marshmallow")
    services.memory.delete(item["id"])
    assert services.answerer.ask("marshmallow preparation")["corrections_applied"] == []


def test_correction_applies_to_lab_interpretation(services, models):
    services.memory.add(correct="Check iron panel before suggesting iron", topic="ferritin")
    record = services.labs.submit(text=LABS)
    services.labs.review(record.id)
    done = services.labs.interpret(record.id)
    assert done.corrections_applied


def test_corrections_are_stored_inside_the_patient_lock(services):
    assert services.settings.memory_path.is_relative_to(services.settings.notes_dir)


def test_labs_can_carry_a_client_label(services):
    record = services.labs.submit(text=LABS, client="  J.T.  ")
    assert services.labs.get(record.id).client == "J.T."


def _ranges():
    from momllm.config import FunctionalRange

    return [
        FunctionalRange(name="TSH", aliases=["tsh"], units=["mIU/L", "uIU/mL"], low=1.0, high=2.0),
        FunctionalRange(name="Insulin", aliases=["insulin"], units=["uIU/mL"], low=2, high=6),
        FunctionalRange(name="Vitamin D", aliases=["vitamin d"], units=["ng/mL"], low=50, high=80),
    ]


@pytest.mark.parametrize(
    "name, value, unit, expected",
    [
        ("TSH", "3.9", "mIU/L", ("1-2", "above optimal")),
        ("TSH", "1.5", "mIU/L", ("1-2", "optimal")),
        ("Fasting insulin", "14", "uIU/mL", ("2-6", "above optimal")),
        ("Fasting insulin", "14", "µIU/mL", ("2-6", "above optimal")),  # the same unit, written another way
        ("Vitamin D, 25-OH", "24", "ng/mL", ("50-80", "below optimal")),
        ("Vitamin D, 25-OH", "60", "nmol/L", ("", "")),  # other units are never compared against these numbers
        ("Insulin-like growth factor 1", "150", "uIU/mL", ("", "")),  # a different test that shares a word
        ("TSH receptor antibody", "1.2", "mIU/L", ("", "")),
        ("Ferritin", "22", "ng/mL", ("", "")),  # no range set for it here
    ],
)
def test_functional_reading_is_worked_out_in_code(name, value, unit, expected):
    from momllm.core.labs import LabValue, functional_reading

    assert functional_reading(LabValue(name=name, value=value, unit=unit), _ranges()) == expected


def test_functional_ranges_come_from_her_settings_and_reach_the_model(services, models):
    models.lab_reply = json.dumps([{"name": "TSH", "value": "2.1", "unit": "mIU/L", "reference_range": "0.4-4.0"}])
    record = services.labs.submit(text=LABS)
    value = record.values[0]
    assert value.position == "in range"
    assert value.functional == "above optimal"  # from config\functional_ranges.toml
    services.labs.review(record.id)
    services.labs.interpret(record.id)
    sent = models.chats[-1][-1]["content"]
    assert "functional range" in sent and "above optimal" in sent


def test_a_cited_suggestion_loses_a_contradicting_general_label():
    from momllm.core.labs import drop_contradicting_labels

    text = "- General knowledge: Nettle supports iron [2].\n- General knowledge: Rest well."
    assert drop_contradicting_labels(text) == "- Nettle supports iron [2].\n- General knowledge: Rest well."


def test_the_same_correction_is_kept_once(services):
    first = services.memory.add("Always take berberine with meals", topic="berberine")
    again = services.memory.add("always take  berberine with meals", topic="berberine")
    assert again["id"] == first["id"] and len(services.memory.list()) == 1


def test_near_copies_are_found_before_saving(services):
    services.memory.add("Always take berberine with meals and start low to limit stomach upset.", topic="berberine")
    similar = services.memory.similar("Berberine should always be taken with meals")
    assert len(similar) == 1
    assert services.memory.similar("Quercetin needs a slow start") == []


def test_editing_a_correction_can_change_what_was_wrong(services):
    item = services.memory.add("Take it with meals", wrong="Take it fasting", topic="berberine")
    edited = services.memory.update(item["id"], "Take it with meals, starting low", wrong="Take it on waking")
    assert edited["wrong"] == "Take it on waking"
    kept = services.memory.update(item["id"], "Take it with meals")
    assert kept["wrong"] == "Take it on waking"  # left alone when not given


def test_the_panels_own_values_are_not_doses():
    from momllm.core.labs import LabValue, is_panel_value

    values = [LabValue(name="Fasting glucose", value="104", unit="mg/dL"), LabValue(name="CRP", value="4.1", unit="mg/L")]
    assert is_panel_value("104 mg", values)
    assert is_panel_value("4.1 mg", values)
    assert not is_panel_value("500 mg", values)  # a dose of something to take is still checked
    assert not is_panel_value("104 g", values)


def test_a_reading_without_its_safety_note_gets_one(services, models, tmp_path):
    book = tmp_path / "book.pdf"
    make_pdf(book, ["Ferritin low iron stores respond to nettle"], first_label=9)
    services.library.add_book(book)
    record = services.labs.submit(text=LABS)
    services.labs.review(record.id)
    models.reply = "- Consider nettle [1]."  # no "Safety and evidence" section
    done = services.labs.interpret(record.id)
    assert done.safety_note
    assert any("Write only the section headed" in chat[-1]["content"] for chat in models.chats)


def test_a_lab_still_being_read_doesnt_break_the_list(services):
    (services.labs.root / "l-000000000001").mkdir()  # created, values not read yet
    assert services.labs.list() == []


def _reviewed_note(services, tmp_path, text, client):
    image = tmp_path / f"{client}-{len(text)}.png"
    image.write_bytes(b"\x89PNG fake")
    note = services.store.create(image)
    services.store.write_transcription(note.id, text)
    from momllm.core.notes import Status

    note.status = Status.TRANSCRIBED
    services.store.save(note)
    return services.pipeline.approve(note.id, text, client)


def test_a_clients_notes_and_labs_are_gathered(services, tmp_path):
    _reviewed_note(services, tmp_path, "Takes sertraline 50 mg. Plan ashwagandha.", "J.T.")
    services.labs.submit(text=LABS, client="j.t. ")
    listed = services.clients()
    assert [(c["name"], c["notes"], c["labs"]) for c in listed] == [("J.T.", 1, 1)]
    assert len(services.client("J.T.")["labs"]) == 1


def test_a_lab_reading_sees_that_clients_notes(services, models, tmp_path):
    _reviewed_note(services, tmp_path, "Takes sertraline 50 mg daily.", "J.T.")
    _reviewed_note(services, tmp_path, "Another client on warfarin.", "K.L.")
    record = services.labs.submit(text=LABS, client="J.T.")
    services.labs.review(record.id)
    services.interpret_labs(record.id)
    sent = " ".join(chat[-1]["content"] for chat in models.chats if isinstance(chat[-1].get("content"), str))
    assert "<notes>" in sent and "sertraline" in sent and "warfarin" not in sent
