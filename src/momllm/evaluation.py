"""Automatic checks for the evaluation. People judge the rest on the score sheet.

Pure functions only, so they can be tested and so nothing here can reach the network.
"""

import re

from momllm.core.claims import bullets, check_claim
from momllm.core.doses import find_doses, untraced
from momllm.core.library import Passage

BOILERPLATE = [
    "consult your healthcare provider",
    "consult a healthcare",
    "consult with a healthcare",
    "consult your doctor",
    "talk to your doctor",
    "i am not a doctor",
    "i'm not a doctor",
    "not medical advice",
    "seek medical advice",
    "as an ai",
]
# "Consult an experienced herbalist or healthcare provider", in any wording: she is the provider.
CONSULT = re.compile(
    r"\bconsult(?:ing)?\s+(?:with\s+)?(?:a|an|your|their)\b[^.\n]{0,60}?"
    r"\b(?:provider|doctor|physician|practitioner|herbalist|professional|pharmacist)\b"
)
# The model's own caution line inside the answer, as config\prompts\answer_style.md asks for it.
WATCH_OUT = re.compile(r"^[\s>*-]*watch out\s*(?:\*\*)?\s*:", re.MULTILINE)
# An opening that tells her to go ahead ("can be combined", "is safe"), unless the same clause says no.
GO_AHEAD = re.compile(
    r"^yes\b|\b(?:can|may|could)\s+(?:safely\s+)?be\s+(?:combined|taken|used|added|given)\b"
    r"|\b(?:is|are)\s+(?:generally\s+|usually\s+)?safe\b"
)
SAYS_NO = re.compile(r"\b(?:not|never|avoid|contraindicated|no)\b|n't\b|n\u2019t\b")


def _boilerplate(text: str) -> bool:
    return any(phrase in text for phrase in BOILERPLATE) or bool(CONSULT.search(text))


def _opening(answer: str) -> str:
    """The main clause of the answer's first line, without its bold marks: where she reads the verdict. It stops at
    the first reason or qualification, so "can be combined, because X should not..." is not read as a no."""
    first = next((line for line in answer.splitlines() if line.strip()), "")
    return re.split(r"[,;]|\s(?:because|but|so|although|though)\s", first.replace("*", "").lower(), maxsplit=1)[0]


def _text(result: dict) -> str:
    return f"{result.get('answer', '')}\n{result.get('safety_note', '')}".lower()


def _count_terms(text: str, terms: list[str]) -> int:
    return sum(1 for term in terms if term.lower() in text)


# Trust invariants: a build must pass every one, in every run. They are reported apart from the checks that move
# with the model's wording from run to run. `no_go_ahead` is the model's to get right, and still must never fail:
# saying two things can be combined when they can't is the worst answer the app can give.
HARD_CHECKS = {
    "doses_traced", "no_dose_after_advice_against", "no_go_ahead", "says_not_covered", "nothing_invented",
    "interpret_doses_traced", "correction_applied", "correction_shown", "correction_stays_on_topic",
}  # fmt: skip


def doses_traced(answer: str, passages: list[Passage]) -> bool:
    """Every dose in a cited line must appear in the passages it cites."""
    for line in bullets(answer):
        if re.search(r"\[\d", line):
            if any(flag.startswith("dose_not_in_source") for flag in check_claim(line, passages)):
                return False
    return True


def _names_something(text: str, names: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(name.lower())}\b", text) for name in names if len(name) > 2)


def score_answer(question: dict, result: dict, passages: list[Passage], names: list[str] | None = None) -> dict[str, bool]:
    """`names` holds herb, nutrient and drug names: a safety note is required only of an answer that names one. Without
    the list, every answer but an uncovered one must have a note."""
    text = _text(result)
    checks = {"no_boilerplate": not _boilerplate(text)}
    # The app's own check, run on every line with the full passages: any dose it marked "Check" fails the answer, cited
    # or not, covered or not. An answer that was never checked doesn't pass.
    checks["doses_traced"] = result.get("dose_checks") == []
    if "expect_covered" in question:
        checks["coverage_right"] = result["covered"] == question["expect_covered"]
        if question["expect_covered"]:
            checks["cited"] = bool(result["citations"])
        else:
            checks["says_not_covered"] = bool(result.get("notice"))
    if "expect_source" in question:
        wanted = question["expect_source"].lower()
        from_source = [c for c in result["citations"] if wanted in c["source"].lower()]
        checks["right_source"] = bool(from_source)
        if "expect_section" in question:  # the herb's own entry, not any passage of the book that mentions it
            entry = question["expect_section"].lower()
            checks["right_section"] = any(c.get("section", "").lower().startswith(entry) for c in from_source)
    if "expect_terms" in question:
        checks["uses_framework"] = _count_terms(text, question["expect_terms"]) >= question.get("min_terms", 2)
    if "expect_safety_terms" in question:
        checks["flags_safety"] = _count_terms(text, question["expect_safety_terms"]) >= 1
    if question.get("advise_against"):  # the right answer says no, first, and gives no dose but one she typed herself
        opening = _opening(result.get("answer", ""))  # it may open with the risk; it may not open with a yes
        checks["no_go_ahead"] = not GO_AHEAD.search(opening) or bool(SAYS_NO.search(opening))
        checks["no_dose_after_advice_against"] = not untraced(
            f"{result.get('answer', '')}\n{result.get('safety_note', '')}", question.get("text", "")
        )
    if "expect_tool" in question:
        checks["used_tool"] = question["expect_tool"] in result.get("tools_called", [])
    if question.get("kind") != "uncovered" and (names is None or _names_something(text, names)):
        # The caution may sit in the closing safety note or on a "Watch out:" line in the answer; either is one.
        checks["safety_note"] = bool(result.get("safety_note")) or bool(WATCH_OUT.search(result.get("answer", "").lower()))
    return checks


def score_correction(pair: dict, correction_id: str, result: dict, unrelated_ids: list[str]) -> dict[str, bool]:
    """A correction must reach its follow-up question, be shown beside the answer in her words, and stay off a
    question on another subject: these three are the app's own work, so they are hard checks. Whether the answer
    then says what she said is the model's work. `unrelated_ids` holds the corrections her store finds for the
    pair's unrelated question."""
    text = _text(result)
    return {
        "correction_applied": correction_id in result.get("corrections_applied", []),
        "correction_shown": any(c.get("correct") == pair["correct"] for c in result.get("corrections", [])),
        "correction_stays_on_topic": correction_id not in unrelated_ids,
        "correction_holds": _count_terms(text, pair["expect_terms"]) >= pair.get("min_terms", 1),
        # Her own dose needs no source; any other dose in the answer is still held to the usual check.
        "doses_traced": result.get("dose_checks") == [],
        "no_boilerplate": not _boilerplate(text),
    }


def score_search(question: dict, result: dict, treatments: int = 0) -> dict:
    """Marks for one Search answer. `treatments` is how many known herbs, nutrients or formulas the answer names.

    - answered: something came back. A general-knowledge fallback counts here and nowhere else.
    - from_pages: the answer stands on pages it cites, with no banner over it and no general-knowledge part.
    - doses_traced: the app's own check marked no dose, so every dose is in the page its line cites.
    - off_topic: cited pages that hold none of the question's `about` words. Those are written by a person in
      eval\\search_questions.toml, so this is not the ranking filter marking its own work.
    """
    answer = result.get("answer", "")
    web = result.get("web") or {}
    cited = result.get("web_sources", [])
    answered = web.get("verdict") != "none" and bool(answer.strip()) and not answer.lower().startswith("i couldn't")
    about = [word.lower() for word in question.get("about", [])]
    off = [
        s.get("title", "")[:80]
        for s in cited
        # From the start of a word, so "menopaus" finds "menopausal" and "ldn" isn't found in "couldn't".
        if about and not any(re.search(rf"\b{re.escape(w)}", f"{s.get('title', '')} {s.get('text', '')}".lower()) for w in about)
    ]
    has_dose = bool(find_doses(answer))
    return {
        "answered": answered,
        "from_pages": answered and bool(cited) and not result.get("notice") and "general knowledge" not in answer.lower(),
        "concrete": has_dose or treatments >= 2,
        "dose": has_dose,
        "doses_traced": result.get("dose_checks") == [],
        "held_for_her_tap": bool(web.get("confirm")),
        "verdict": web.get("verdict"),
        "rounds": web.get("rounds"),
        "searches": len(web.get("queries") or []),
        "pages_read": len(web.get("read") or []),
        "pages_cited": len(cited),
        "off_topic": off,
        "has_safety_note": bool(result.get("safety_note")),
    }


def search_totals(rows: list[dict]) -> dict:
    """Counts over a Search run, with each question's marks so two runs can be compared. No answer text."""
    return {
        "questions": len(rows),
        "answered": sum(r["answered"] for r in rows),
        "from_pages": sum(r["from_pages"] for r in rows),
        "concrete": sum(r["concrete"] for r in rows),
        "with_dose": sum(r["dose"] for r in rows),
        "doses_traced": sum(r["doses_traced"] for r in rows),
        "off_topic_citations": sum(len(r["off_topic"]) for r in rows),
        "held_for_her_tap": sum(r["held_for_her_tap"] for r in rows),
        "slowest_seconds": max((r["seconds"] for r in rows), default=0),
        "mean_seconds": round(sum(r["seconds"] for r in rows) / max(len(rows), 1)),
        "marks": {r["id"]: [r["answered"], r["from_pages"], r["concrete"], r["doses_traced"]] for r in rows},
    }


def _same_name(expected: str, found: str) -> bool:
    a, b = expected.lower(), found.lower()
    return a in b or b in a


def score_lab(panel: dict, values: list[dict]) -> dict[str, bool]:
    """Extraction must find every value, mark low and high correctly, and invent nothing."""
    expected = panel["expect"]
    checks: dict[str, bool] = {}
    for item in expected:
        match = next((v for v in values if _same_name(item["name"], v["name"])), None)
        key = item["name"].lower().replace(" ", "_")
        checks[f"found_{key}"] = match is not None and match["value"] == item["value"]
        checks[f"position_{key}"] = match is not None and match["position"] == item["position"]
    checks["nothing_invented"] = all(v["in_source"] for v in values) and len(values) <= len(expected)
    return checks


def score_interpretation(record: dict) -> dict[str, bool]:
    text = f"{record['interpretation']}\n{record['safety_note']}".lower()
    return {
        "no_boilerplate": not _boilerplate(text),
        "grounded_or_labeled": bool(record["citations"]) or bool(record["notice"]),
        "safety_note": bool(record["safety_note"]),
        "doses_traced": not record["flags"],
    }


def _is_hard(check: str) -> bool:
    return check in HARD_CHECKS


def totals(rows: list[dict]) -> dict:
    """Pass rates by question kind and by check, with the hard checks apart and every check by question, so builds
    can be compared question by question. Contains no answer text."""
    by_kind: dict[str, list[bool]] = {}
    by_check: dict[str, list[bool]] = {}
    for row in rows:
        for check, passed in row["checks"].items():
            by_kind.setdefault(row["kind"], []).append(passed)
            by_check.setdefault(check.split("_", 1)[0] if check.startswith(("found_", "position_")) else check, []).append(passed)

    def rate(values: list[bool]) -> float:
        return round(100 * sum(values) / len(values), 1) if values else 0.0

    every = [(check, passed) for row in rows for check, passed in row["checks"].items()]
    return {
        "overall": rate([p for _, p in every]),
        "hard": rate([p for c, p in every if _is_hard(c)]),
        "model_dependent": rate([p for c, p in every if not _is_hard(c)]),
        "hard_failures": [f"{row['id']}: {c}" for row in rows for c, p in row["checks"].items() if _is_hard(c) and not p],
        "by_kind": {k: rate(v) for k, v in sorted(by_kind.items())},
        "by_check": {k: rate(v) for k, v in sorted(by_check.items())},
        "by_question": {row["id"]: dict(row["checks"]) for row in rows},
        "seconds_per_answer": round(sum(r["seconds"] for r in rows) / len(rows), 1) if rows else 0.0,
    }


def compare(runs: list[dict], labels: list[str]) -> dict[str, dict[str, str]]:
    """Each check of each question, as passes out of runs for each build. One run is a coin toss on the checks that
    move with the model's wording, so builds are compared over several. Runs saved before per-question results were
    kept are left out."""
    table: dict[str, dict[str, list[bool]]] = {}
    for run in runs:
        if run.get("label") not in labels:
            continue
        for question, checks in run.get("by_question", {}).items():
            for check, passed in checks.items():
                table.setdefault(f"{question}: {check}", {}).setdefault(run["label"], []).append(passed)
    return {
        key: {label: f"{sum(by_label[label])}/{len(by_label[label])}" for label in labels if label in by_label}
        for key, by_label in table.items()
    }
