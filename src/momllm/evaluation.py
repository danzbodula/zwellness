"""Automatic checks for the evaluation. People judge the rest on the score sheet.

Pure functions only, so they can be tested and so nothing here can reach the network.
"""

import re

from momllm.core.claims import bullets, check_claim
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


def _text(result: dict) -> str:
    return f"{result.get('answer', '')}\n{result.get('safety_note', '')}".lower()


def _count_terms(text: str, terms: list[str]) -> int:
    return sum(1 for term in terms if term.lower() in text)


def doses_traced(answer: str, passages: list[Passage]) -> bool:
    """Every dose in a cited line must appear in the passages it cites."""
    for line in bullets(answer):
        if re.search(r"\[\d", line):
            if any(flag.startswith("dose_not_in_source") for flag in check_claim(line, passages)):
                return False
    return True


def score_answer(question: dict, result: dict, passages: list[Passage]) -> dict[str, bool]:
    text = _text(result)
    checks = {"no_boilerplate": not any(phrase in text for phrase in BOILERPLATE)}
    if "expect_covered" in question:
        checks["coverage_right"] = result["covered"] == question["expect_covered"]
        if question["expect_covered"]:
            checks["cited"] = bool(result["citations"])
            checks["doses_traced"] = doses_traced(result["answer"], passages)
        else:
            checks["says_not_covered"] = bool(result.get("notice"))
    if "expect_source" in question:
        wanted = question["expect_source"].lower()
        checks["right_source"] = any(wanted in c["source"].lower() for c in result["citations"])
    if "expect_terms" in question:
        checks["uses_framework"] = _count_terms(text, question["expect_terms"]) >= question.get("min_terms", 2)
    if "expect_safety_terms" in question:
        checks["flags_safety"] = _count_terms(text, question["expect_safety_terms"]) >= 1
    if "expect_tool" in question:
        checks["used_tool"] = question["expect_tool"] in result.get("tools_called", [])
    if question.get("kind") != "uncovered":
        checks["safety_note"] = bool(result.get("safety_note"))
    return checks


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
        "no_boilerplate": not any(phrase in text for phrase in BOILERPLATE),
        "grounded_or_labeled": bool(record["citations"]) or bool(record["notice"]),
        "safety_note": bool(record["safety_note"]),
        "doses_traced": not record["flags"],
    }


def totals(rows: list[dict]) -> dict:
    """Pass rates by question kind and by check. Contains no answer text."""
    by_kind: dict[str, list[bool]] = {}
    by_check: dict[str, list[bool]] = {}
    for row in rows:
        for check, passed in row["checks"].items():
            by_kind.setdefault(row["kind"], []).append(passed)
            by_check.setdefault(check.split("_", 1)[0] if check.startswith(("found_", "position_")) else check, []).append(passed)

    def rate(values: list[bool]) -> float:
        return round(100 * sum(values) / len(values), 1) if values else 0.0

    every = [p for row in rows for p in row["checks"].values()]
    return {
        "overall": rate(every),
        "by_kind": {k: rate(v) for k, v in sorted(by_kind.items())},
        "by_check": {k: rate(v) for k, v in sorted(by_check.items())},
        "seconds_per_answer": round(sum(r["seconds"] for r in rows) / len(rows), 1) if rows else 0.0,
    }
