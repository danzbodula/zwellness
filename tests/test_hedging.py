"""Recognising a question that asks for a dose, and a text that gives one."""

from momllm.core.hedging import asks_for_dose, mentions_dose


def test_a_dose_question_and_a_dose_answer_are_recognised():
    assert asks_for_dose("What is the recommended dosage of ivermectin for COVID?")
    assert asks_for_dose("How much magnesium should she take?")
    assert not asks_for_dose("Which herbs calm vata?")
    assert mentions_dose("Give 0.2 mg/kg once a day [1].")
    assert mentions_dose("500 mcg of B12")
    assert not mentions_dose("Take it twice a day.")
