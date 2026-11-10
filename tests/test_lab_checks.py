"""REVIEW.md finding 12: a lab value is tied to its own marker's line, lines that weren't read are shown to her, any
dose without a source is marked, and a reading that cites nothing says so. Made-up panels only."""

import json

import pytest

from conftest import make_pdf
from momllm.core.errors import NotAllowed
from momllm.core.labs import LabValue, beside_its_marker, unread_lines

PANEL = "Fake Testperson\nFerritin 14 ng/mL (30-300)\nTSH 3.8 mIU/L (0.4-4.0)\nVitamin D, 25-OH 22 ng/mL (30-100)"


def rows(*triples) -> str:
    return json.dumps([{"name": n, "value": v, "unit": u, "reference_range": ""} for n, v, u in triples])


# ---- Each value belongs to its marker's line ----


def test_swapped_values_are_caught(services, models):
    models.lab_reply = rows(("Ferritin", "3.8", "ng/mL"), ("TSH", "14", "mIU/L"))
    record = services.labs.submit(text=PANEL)
    assert [v.in_source for v in record.values] == [False, False]
    assert all(v.misplaced for v in record.values)  # the numbers are in the report, beside other markers
    with pytest.raises(NotAllowed):
        services.labs.review(record.id)


def test_values_beside_their_markers_pass(services, models):
    models.lab_reply = rows(("Ferritin", "14", "ng/mL"), ("TSH", "3.8", "mIU/L"), ("Vitamin D", "22", "ng/mL"))
    record = services.labs.submit(text=PANEL)
    assert all(v.in_source and not v.misplaced for v in record.values)


def test_a_value_on_the_line_under_its_marker_passes():
    wrapped = "Ferritin\n14 ng/mL\nTSH\n3.8 mIU/L"
    assert beside_its_marker(LabValue(name="Ferritin", value="14"), wrapped)
    assert not beside_its_marker(LabValue(name="Ferritin", value="3.8"), wrapped)


def test_the_next_markers_line_is_not_borrowed():
    assert not beside_its_marker(LabValue(name="Ferritin", value="3.8"), "Ferritin 14 ng/mL\nTSH 3.8 mIU/L")


def test_a_marker_the_report_names_differently_is_not_judged_by_line():
    assert beside_its_marker(LabValue(name="Hemoglobin A1c", value="5.9"), "HbA1c 5.9 %")


def test_free_t3_and_free_t4_are_told_apart():
    report = "Free T4 1.1 ng/dL\nFree T3 2.4 pg/mL"
    assert beside_its_marker(LabValue(name="Free T4", value="1.1"), report)
    assert not beside_its_marker(LabValue(name="Free T4", value="2.4"), report)


# ---- Lines with numbers that weren't read ----


def test_lines_that_were_not_read_are_listed():
    values = [LabValue(name="Ferritin", value="14"), LabValue(name="TSH", value="3.8")]
    assert unread_lines(PANEL, values) == ["Vitamin D, 25-OH 22 ng/mL (30-100)"]


def test_dates_page_numbers_and_plain_text_are_not_listed():
    report = "Collected 3/14/2026\nPage 1 of 2\nFake Testperson\nFerritin 14 ng/mL\nComment: recheck in 8 weeks"
    assert unread_lines(report, [LabValue(name="Ferritin", value="14")]) == ["Comment: recheck in 8 weeks"]


def test_the_record_carries_the_unread_lines_until_she_adds_them(services, models):
    models.lab_reply = rows(("Ferritin", "14", "ng/mL"), ("TSH", "3.8", "mIU/L"))
    record = services.labs.submit(text=PANEL)
    assert record.unread_lines == ["Vitamin D, 25-OH 22 ng/mL (30-100)"]
    values = [v.model_dump() for v in record.values] + [{"name": "Vitamin D", "value": "22", "unit": "ng/mL"}]
    assert services.labs.review(record.id, values).unread_lines == []


# ---- Doses in a reading ----


def reading(services, models, tmp_path, reply: str, book: str | None = "Ferritin low iron stores respond to nettle, 300 mg twice a day"):
    if book:
        path = tmp_path / "book.pdf"
        make_pdf(path, [book], first_label=9)
        services.library.add_book(path)
    models.lab_reply = rows(("Ferritin", "14", "ng/mL"))
    record = services.labs.submit(text=PANEL)
    services.labs.review(record.id)
    models.reply = reply
    return services.labs.interpret(record.id)


def test_a_general_knowledge_dose_is_marked(services, models, tmp_path):
    done = reading(services, models, tmp_path, "- Nettle 300 mg twice a day [1].\n- General knowledge: iron bisglycinate 25 mg a day.\n\n**Safety and evidence**\nA note.")
    assert done.flags == ["dose_uncited: 25 mg"]


def test_a_dose_its_cited_passage_does_not_hold_is_marked(services, models, tmp_path):
    done = reading(services, models, tmp_path, "- Nettle 900 mg twice a day [1].\n\n**Safety and evidence**\nA note.")
    assert done.flags == ["dose_not_in_source: 900 mg"]


def test_a_dose_in_a_reading_from_no_source_is_marked(services, models, tmp_path):
    done = reading(services, models, tmp_path, "- Iron bisglycinate 25 mg a day.\n\n**Safety and evidence**\nA note.", book=None)
    assert done.flags == ["dose_uncited: 25 mg"]


def test_the_panels_own_numbers_are_not_marked(services, models, tmp_path):
    done = reading(services, models, tmp_path, "- Ferritin at 14 ng/mL is low; consider nettle [1].\n\n**Safety and evidence**\nA note.")
    assert done.flags == []


# ---- A reading that cites nothing says so ----


def test_a_reading_with_sources_found_but_none_cited_says_so(services, models, tmp_path):
    done = reading(services, models, tmp_path, "- Consider nettle for low iron stores.\n\n**Safety and evidence**\nA note.")
    assert done.citations == []
    assert "cites none of your sources" in done.notice


# ---- A marker the report names in other words, and the corrections behind a reading ----


def test_a_marker_named_in_other_words_is_judged_by_its_aliases(settings):
    ranges = settings.functional_ranges()
    report = "HbA1c 5.9 %\nTSH 5.4 mIU/L"
    assert beside_its_marker(LabValue(name="Hemoglobin A1c", value="5.9"), report, ranges)
    assert not beside_its_marker(LabValue(name="Hemoglobin A1c", value="5.4"), report, ranges)  # that is the TSH
    assert beside_its_marker(LabValue(name="Thyrotropin", value="5.4"), report, ranges)
    # A marker with no alias on any line still has no line to judge by, so it passes as before.
    assert beside_its_marker(LabValue(name="Zonulin", value="5.4"), report, ranges)


def test_a_reading_shows_the_corrections_it_used(services, models):
    services.memory.add(correct="Check iron panel before suggesting iron", topic="ferritin")
    record = services.labs.submit(text=PANEL)
    services.labs.review(record.id, [{"name": "Ferritin", "value": "14", "unit": "ng/mL", "reference_range": "30-300"}])
    done = services.labs.interpret(record.id)
    assert [c["correct"] for c in done.corrections] == ["Check iron panel before suggesting iron"]
    assert services.labs.get(record.id).corrections == done.corrections


def test_a_dose_from_her_own_correction_is_not_marked_in_a_reading(services, models, tmp_path):
    services.memory.add(correct="For low ferritin I give iron bisglycinate 25 mg every other day", topic="ferritin")
    done = reading(services, models, tmp_path, "- Iron bisglycinate 25 mg every other day.\n\n**Safety and evidence**\nA note.", book=None)
    assert done.flags == []
