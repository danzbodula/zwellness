"""Checks that written claims trace back to sources. These checks don't rely on the model."""

import re

from momllm.core.flags import DOSE
from momllm.core.library import Passage

CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")  # models write both [1] and [1, 2]
BULLET = re.compile(r"^\s*[-*•]\s+(.*\S)\s*$")


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def cited_numbers(text: str, passage_count: int) -> list[int]:
    numbers = sorted({int(n) for group in CITATION.findall(text) for n in group.split(",")})
    return [n for n in numbers if 1 <= n <= passage_count]


BRACKETED_GENERAL = re.compile(r"\s*\[\s*General knowledge:?\s*\]", re.IGNORECASE)
LEADING_BULLET = re.compile(r"^(\s*[-*•]\s+)?(.*)$")


def tidy_general_labels(text: str) -> str:
    """Models sometimes write the label as a citation, "[General knowledge:]". It moves to the front of an uncited
    line, where it reads as a label, and is dropped from a cited one, where the citation stands."""
    lines = []
    for line in text.splitlines():
        if BRACKETED_GENERAL.search(line):
            line = BRACKETED_GENERAL.sub("", line)
            if not CITATION.search(line):
                match = LEADING_BULLET.match(line)
                line = f"{match[1] or ''}General knowledge: {match[2].strip()}"
        lines.append(line)
    return "\n".join(lines)


def strip_citations(text: str) -> str:
    """Removes citation marks where there are no passages, so nothing points at a source that isn't there."""
    return re.sub(r"\s*" + CITATION.pattern, "", text)


def check_claim(text: str, passages: list[Passage]) -> list[str]:
    """Returns problems with one claim: no citation, or a dose its sources don't contain."""
    numbers = cited_numbers(text, len(passages))
    if not numbers:
        return ["no_citation"]
    cited = _squash(" ".join(passages[n - 1].text for n in numbers))
    return [
        f"dose_not_in_source: {m.group()}" for m in DOSE.finditer(text) if _squash(m.group()) not in cited
    ]


def bullets(text: str) -> list[str]:
    found = [m.group(1) for line in text.splitlines() if (m := BULLET.match(line))]
    return found or [line.strip() for line in text.splitlines() if line.strip()]
