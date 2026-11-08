"""The two small-model habits around a dose: denying one it then gives, and gating a protocol behind a
prescription. Both are removed in code, because a prompt alone didn't stop them."""

from momllm.core.hedging import (
    asks_for_dose,
    drop_false_dose_disclaimer,
    drop_false_dose_limit,
    drop_gatekeeping,
    drop_gatekeeping_block,
    mentions_dose,
)


def test_a_denied_dose_that_is_then_given_loses_the_denial():
    answer = (
        "I don't have a specific recommended dosage for ivermectin for treating COVID-19 in your sources.\n"
        "General knowledge: Ivermectin has been mentioned in relation to COVID-19.\n\n"
        "| Treatment context | Dose |\n|---|---|\n| Active infection | 0.2 mg/kg once a day [1] |"
    )
    fixed = drop_false_dose_disclaimer(answer)
    assert not fixed.startswith("I don't have")
    assert "0.2 mg/kg" in fixed
    assert fixed.startswith("General knowledge:")


def test_a_general_knowledge_line_that_denies_the_dose_goes_too():
    answer = (
        "I don't have a specific recommended dosage for ivermectin for treating COVID-19 in your sources.\n"
        "General knowledge: Ivermectin is a medication mentioned for COVID-19, but standardized dosing for this "
        "use is not detailed in the provided texts.\n\n"
        "| Active infection | 0.2 mg/kg once a day [1] |"
    )
    fixed = drop_false_dose_disclaimer(answer)
    assert "0.2 mg/kg" in fixed
    assert "I don't have" not in fixed
    assert "not detailed" not in fixed
    assert "Active infection" in fixed


def test_a_missing_dose_for_one_group_is_left_alone():
    answer = "Adults take 0.2 mg/kg [1]. I don't have a dose for children in your sources."
    assert "children" in drop_false_dose_disclaimer(answer)


def test_a_table_that_says_no_dose_is_not_rewritten():
    answer = "| Dose | 0.2 mg/kg [1] |\n| Note | no dose is given in the sources |"
    assert drop_false_dose_disclaimer(answer) == answer


def test_a_what_to_watch_block_that_only_gates_is_dropped():
    answer = "**What to watch**: The source frames this as requiring a physician's prescription [1]."
    assert drop_gatekeeping_block(answer) == ""
    kept = "**What to watch**: 0.2 mg/kg is the most a day; a prescription is required [1]."
    assert drop_gatekeeping_block(kept) == kept


def test_a_dose_limit_line_with_no_dose_is_dropped():
    answer = (
        "| Active infection | 0.2 mg/kg once a day [1] |\n"
        "Dose limit**: Ivermectin must be physician-prescribed for COVID-19 use [1] .\n"
        "Dose limit: 0.2 mg/kg is the most a day [1]."
    )
    fixed = drop_false_dose_limit(answer)
    assert "physician-prescribed" not in fixed
    assert "0.2 mg/kg is the most" in fixed


def test_a_prescription_gate_is_not_a_safety_bullet():
    note = (
        "- **Dose limit**: Ivermectin requires a physician's prescription [1].\n"
        "- **Interaction**: it adds to warfarin's effect [1].\n"
        "- **Contraindication**: avoid in pregnancy; consult a provider [2]."
    )
    fixed = drop_gatekeeping(note)
    assert "prescription" not in fixed
    assert "consult a provider" not in fixed
    assert "warfarin" in fixed
    assert "avoid in pregnancy" in fixed  # the real caution in the same bullet is kept


def test_a_numbered_bullet_keeps_its_wording():
    note = "- **Dose limit**: 0.2 mg/kg, physician-prescribed [1]."
    assert drop_gatekeeping(note) == note


def test_a_dose_question_and_a_dose_answer_are_recognised():
    assert asks_for_dose("What is the recommended dosage of ivermectin for COVID?")
    assert asks_for_dose("How much magnesium should she take?")
    assert not asks_for_dose("Which herbs calm vata?")
    assert mentions_dose("Give 0.2 mg/kg once a day [1].")
    assert mentions_dose("500 mcg of B12")
    assert not mentions_dose("Take it twice a day.")
