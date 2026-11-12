"""REVIEW.md finding 5: one dose pattern, and a check on every chat and Search answer that marks a dose she should
check. Made-up doses only."""

import pytest

from momllm.core.doses import DOSE, check_doses, find_doses, untraced
from momllm.core.research.web_answer import WebFinding, WebSource


@pytest.mark.parametrize(
    ("dose", "source"),
    [
        ("50 mg", "The monograph gives 150 mg at night."),
        ("1 g", "Crush 1 garlic clove into honey."),
        ("200-400 mg", "Most trials used 400 mg."),
        ("2 cups", "Drink a cup after meals."),
        ("500 mg", "Take 500 mcg under the tongue."),
        ("0.2 mg", "Give 0.2 mg/kg once."),
        ("1 g", "Take 100 mg with food."),
        ("two capsules", "Take 3 capsules a day."),
        ("3 capsules", "Take two capsules a day."),
        ("one to three cups", "Drink one to two cups a day."),
    ],
)
def test_a_dose_the_source_doesnt_hold_is_untraced(dose, source):
    assert untraced(f"Take {dose} daily.", source) == [dose]


@pytest.mark.parametrize(
    ("dose", "source"),
    [
        ("1,000 mg", "Take 1000 mg with food."),
        ("500 mg", "Most trials used 250–500 mg twice a day."),
        ("300 to 600 mg", "The usual range is 300-600 mg."),
        ("2 teaspoons", "Stir 2 tsp into water."),
        ("400 µg", "Folate 400 mcg daily."),
        ("0.2 mg/kg", "Give 0.2 mg per kg once."),
        ("4,5 g", "A decoction of 4.5 g."),
        # The same amount in another unit, or with its number written as a word, is the same dose.
        ("1 g", "Take 1000 mg with food."),
        ("1,500 mg", "Up to 1.5 g a day."),
        ("400 mcg", "Folate 0.4 mg daily."),
        ("0.5 L", "Drink 500 ml through the day."),
        ("200 mcg/kg", "Give 0.2 mg/kg once."),
        ("two capsules", "Take 2 capsules a day."),
        ("2 capsules", "Take two capsules a day."),
        ("One to two cups", "Drink 1-2 cups a day."),
    ],
)
def test_a_dose_the_source_holds_is_traced(dose, source):
    assert untraced(f"Take {dose} daily.", source) == []


@pytest.mark.parametrize("text", ["2 cups of the tea", "3 pills at night", "1 teaspoon in water", "10 billion CFU a day", "20 drops", "5 mL"])
def test_household_and_count_units_are_doses(text):
    assert find_doses(text)


def test_a_lab_level_is_not_a_dose_but_a_strength_is():
    assert not find_doses("a fasting glucose of 90 mg/dL") and not find_doses("glucose near 90 mg per dL")
    assert not find_doses("CRP under 1 mg/L")
    assert find_doses("1 mg/mL drops") and find_doses("vitamin D at 400 IU/mL")
    assert find_doses("0.2 mg/kg once a day")
    assert not find_doses("vitamin B6 and B12") and not find_doses("CoQ10 with meals")


def test_a_number_word_is_a_dose_only_as_a_word_of_its_own():
    assert find_doses("two capsules at night") and find_doses("Ten drops in water")
    assert not find_doses("often drops off") and not find_doses("give someone cups of tea")
    assert not find_doses("bone tablets") and not find_doses("one of the capsules")


def test_every_line_and_table_row_is_checked():
    answer = (
        "Start with **berberine 500 mg** twice a day [1].\n\n"
        "| Herb | Dose |\n|---|---|\n| Gymnema | 400 mg [1] |\n| Cinnamon | 2 g |\n\n"
        "General knowledge: inositol is often given at 4 g a day."
    )
    sources = {1: "Berberine 500 mg twice a day with meals."}
    assert check_doses(answer, sources) == [
        {"dose": "400 mg", "problem": "not_in_source"},
        {"dose": "2 g", "problem": "uncited"},
        {"dose": "4 g", "problem": "uncited"},
    ]


def test_a_dose_she_typed_herself_needs_no_source():
    assert check_doses("Sertraline 50 mg is a low dose.", {}, given="My client takes sertraline 50 mg.") == []


def test_there_is_one_dose_pattern():
    import momllm.core.claims as claims
    import momllm.core.flags as flags
    import momllm.core.hedging as hedging

    assert flags.DOSE is DOSE and claims.DOSE is DOSE
    assert not hasattr(hedging, "DOSE_NUMBER")


def test_a_cited_claim_is_checked_with_number_boundaries():
    from momllm.core.claims import check_claim
    from momllm.core.library import Passage

    passage = Passage(title="A made-up book", page="1", section="", text="Valerian 150 mg at night.", similarity=1.0)
    assert check_claim("Valerian 50 mg at night [1].", [passage]) == ["dose_not_in_source: 50 mg"]
    assert check_claim("Valerian 150 mg at night [1].", [passage]) == []


def test_a_chat_answer_marks_the_doses_to_check(services, models, tmp_path):
    from conftest import make_pdf

    path = tmp_path / "book.pdf"
    make_pdf(path, ["Valerian root 150 mg calms a restless mind before sleep"])
    services.library.add_book(path)
    reply = "Valerian root **50 mg** before sleep [1].\n\nGeneral knowledge: some give 300 mg."
    models.reply = reply
    result = services.answerer.ask("Valerian root restless mind sleep")
    assert result["dose_checks"] == [{"dose": "50 mg", "problem": "not_in_source"}, {"dose": "300 mg", "problem": "uncited"}]
    assert result["answer"] == reply  # marked beside the answer; the answer itself is untouched
    models.reply = "Valerian root **150 mg** before sleep [1]."
    assert services.answerer.ask("Valerian root restless mind sleep")["dose_checks"] == []


def test_a_search_answer_marks_the_doses_to_check(services):
    page = WebSource(number=1, title="A made-up page", url="https://example.org/a", text="Quercetin 500 mg twice a day.", site="", category="holistic", evidence="Holistic")
    finding = WebFinding(
        answer="Quercetin **500 mg** twice a day [1], rising to 1,000 mg [1].",
        safety_note="- **Dose limit**: stay under 2 g a day.",
        verdict="definitive",
        sources=[page],
    )
    done = services.web._chat_answer(finding, "What dose of quercetin?")
    assert done["dose_checks"] == [{"dose": "1,000 mg", "problem": "not_in_source"}, {"dose": "2 g", "problem": "uncited"}]


def test_a_table_cell_with_its_own_citation_is_checked_against_that_source():
    sources = {1: "Ashwagandha 300 mg twice a day.", 2: "Rhodiola 200 mg in the morning."}
    # Each cell cites its own source: the 500 mg is not in source 2, and source 1 can't vouch for it.
    row = "| Ashwagandha 300 mg [1] | Rhodiola 500 mg [2] |"
    assert check_doses(row, sources) == [{"dose": "500 mg", "problem": "not_in_source"}]
    # Swapped citations: each dose is in the other cell's source, so both are marked.
    swapped = "| Ashwagandha 300 mg [2] | Rhodiola 200 mg [1] |"
    assert [p["dose"] for p in check_doses(swapped, sources)] == ["300 mg", "200 mg"]


def test_a_table_row_with_a_source_column_still_covers_its_cells():
    sources = {1: "Ashwagandha 300 mg twice a day."}
    assert check_doses("| Ashwagandha | 300 mg | twice a day | [1] |", sources) == []
    assert check_doses("| Ashwagandha | 600 mg | twice a day | [1] |", sources) == [{"dose": "600 mg", "problem": "not_in_source"}]
    assert check_doses("| Ashwagandha | 300 mg | twice a day |", sources) == [{"dose": "300 mg", "problem": "uncited"}]


def test_a_dose_from_her_own_correction_needs_no_source(services, models):
    services.memory.add(correct="For NAC I start at 600 mg once a day, away from food", topic="NAC")
    models.reply = "Start NAC at **600 mg** once a day, away from food."
    assert services.answerer.ask("How do I start a client on NAC?")["dose_checks"] == []
    # Only her number passes: one the model changed is still marked.
    models.reply = "Start NAC at **900 mg** once a day."
    assert services.answerer.ask("How do I start a client on NAC?")["dose_checks"] == [{"dose": "900 mg", "problem": "uncited"}]
