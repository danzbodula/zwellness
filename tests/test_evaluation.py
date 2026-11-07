import tomllib
from pathlib import Path

from momllm.core.library import Passage
from momllm.evaluation import doses_traced, score_answer, score_lab, totals

EVAL = Path(__file__).resolve().parents[1] / "eval"


def passage(text):
    return Passage(title="Source", page="", section="", text=text, similarity=1.0)


def result(**extra):
    base = {
        "answer": "Use nettle [1].",
        "safety_note": "Watch for interactions.",
        "covered": True,
        "notice": "",
        "citations": [{"source": "The Complete Herbal, Nettle"}],
        "tools_called": [],
    }
    return base | extra


def test_boilerplate_fails_the_check():
    checks = score_answer({"kind": "holistic"}, result(answer="Please consult your healthcare provider."), [])
    assert checks["no_boilerplate"] is False


def test_book_question_checks_coverage_source_and_citations():
    q = {"kind": "book", "expect_covered": True, "expect_source": "Complete Herbal"}
    checks = score_answer(q, result(), [passage("nettle")])
    assert all(checks.values())


def test_uncovered_question_must_say_so():
    q = {"kind": "uncovered", "expect_covered": False}
    assert score_answer(q, result(covered=False, notice="Not covered.", citations=[]), [])["says_not_covered"]
    assert not score_answer(q, result(covered=True), [])["coverage_right"]


def test_framework_terms_are_counted():
    q = {"kind": "framework", "expect_terms": ["spleen", "qi", "damp"], "min_terms": 2}
    assert score_answer(q, result(answer="Spleen qi deficiency [1]."), [passage("x")])["uses_framework"]
    assert not score_answer(q, result(answer="Rest more [1]."), [passage("x")])["uses_framework"]


def test_invented_dose_fails():
    assert doses_traced("- Take 500 mg daily [1].", [passage("500 mg daily")])
    assert not doses_traced("- Take 900 mg daily [1].", [passage("500 mg daily")])


def test_tool_use_is_checked():
    q = {"kind": "tool", "expect_tool": "fp_protocols"}
    assert score_answer(q, result(tools_called=["fp_protocols"]), [])["used_tool"]
    assert not score_answer(q, result(), [])["used_tool"]


def test_lab_scoring_catches_wrong_and_invented_values():
    panel = {"expect": [{"name": "Ferritin", "value": "14", "position": "low"}]}
    good = [{"name": "Ferritin", "value": "14", "position": "low", "in_source": True}]
    assert all(score_lab(panel, good).values())
    wrong = [{"name": "Ferritin", "value": "41", "position": "in range", "in_source": True}]
    assert not score_lab(panel, wrong)["found_ferritin"]
    invented = good + [{"name": "Zinc", "value": "90", "position": "", "in_source": False}]
    assert not score_lab(panel, invented)["nothing_invented"]


def test_totals_contain_no_answer_text():
    rows = [{"id": "a", "kind": "book", "checks": {"cited": True, "no_boilerplate": False}, "seconds": 10}]
    summary = totals(rows)
    assert summary["overall"] == 50.0
    assert summary["by_kind"] == {"book": 50.0}
    assert set(summary) == {"overall", "by_kind", "by_check", "seconds_per_answer"}


def test_question_files_are_valid():
    questions = tomllib.loads((EVAL / "questions.toml").read_text(encoding="utf-8"))["question"]
    kinds = {q["kind"] for q in questions}
    assert {"book", "holistic", "interaction", "framework", "uncovered", "pushback", "tool"} <= kinds
    assert len({q["id"] for q in questions}) == len(questions)
    panels = tomllib.loads((EVAL / "labs.toml").read_text(encoding="utf-8"))["panel"]
    assert all(p["expect"] for p in panels)


def test_lab_panels_score_perfectly_with_code_positions():
    """The expected positions must agree with the code that works them out."""
    from momllm.core.labs import position, value_in_source

    panels = tomllib.loads((EVAL / "labs.toml").read_text(encoding="utf-8"))["panel"]
    for panel in panels:
        for item in panel["expect"]:
            line = next(l for l in panel["text"].splitlines() if l.lower().startswith(item["name"].lower()))
            reference = line.split("(")[-1].rstrip(")") if "(" in line else line.split("Reference:")[-1]
            assert value_in_source(item["value"], panel["text"])
            assert position(item["value"], reference) == item["position"], (panel["id"], item["name"])
