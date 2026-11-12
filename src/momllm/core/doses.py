"""Doses: the one pattern that finds them, and the check that each one is in the source it cites.

Everything that looks for an amount to take uses DOSE from here, so the note reader, protocols, lab readings, chat
and Search answers and the evaluation agree on what a dose is. The check only reports. It never changes an answer:
the app marks what it finds "Check", and she decides (ARCHITECTURE.md, D35). No network code, no model calls.
"""

import re
from dataclasses import dataclass

_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "twelve": 12,
}  # fmt: skip
# "two capsules" is a dose, as a word of its own: not the "ten" in "often drops".
_NUMBER = rf"\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:[.,]\d+)?|(?<![A-Za-z])(?:{'|'.join(_WORDS)})(?=[\s\-–—])"
_UNIT = (
    r"mg|mcg|µg|μg|g|kg|ml|l|iu|hdu|units?|(?:billion|million)\s+cfu|cfu|drops?|tsp|tbsp|teaspoons?|tablespoons?|"
    r"cups?|pills?|capsules?|caps?|tablets?"
)
DOSE = re.compile(
    rf"(?<![\d.,])(?:(?<![A-Za-z])(?P<low>{_NUMBER})(?:\s?[-–—]\s?|\s+to\s+))?"  # "300-600 mg": both ends are checked
    rf"(?P<high>{_NUMBER})\s?(?P<unit>{_UNIT})\b"
    r"(?P<per>\s?(?:/|per)\s?(?:kg|ml)\b)?"  # "0.2 mg/kg" and "1 mg/mL" are amounts to take or strengths to give
    r"(?!\s?(?:/|per)\s?(?:dl|l|deciliter|decilitre|liter|litre)\b)",  # "90 mg/dL" is a lab level
    re.IGNORECASE,
)
CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")  # models write both [1] and [1, 2]
_SAME_UNIT = {
    "µg": "mcg", "μg": "mcg", "units": "unit", "drops": "drop", "teaspoon": "tsp", "teaspoons": "tsp",
    "tablespoon": "tbsp", "tablespoons": "tbsp", "cups": "cup", "pills": "pill", "capsules": "capsule",
    "cap": "capsule", "caps": "capsule", "tablets": "tablet",
}  # fmt: skip
_SMALLEST = {"mg": ("mcg", 1e3), "g": ("mcg", 1e6), "kg": ("mcg", 1e9), "l": ("ml", 1e3)}


@dataclass(frozen=True)
class Dose:
    text: str  # as written
    amounts: tuple[tuple[float, str], ...]  # each number with its unit, so both ends of a range are checked


def read_number(text: str) -> float:
    """ "1,000" is a thousand; "4,5" is four and a half; "two" is 2."""
    if text.lower() in _WORDS:
        return float(_WORDS[text.lower()])
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", text):
        return float(text.replace(",", ""))
    return float(text.replace(",", "."))


def _unit(match: re.Match) -> str:
    unit = " ".join(match.group("unit").lower().split())
    unit = _SAME_UNIT.get(unit, unit)
    per = re.sub(r"[\s/]|per", "", (match.group("per") or "").lower())
    return f"{unit}/{per}" if per else unit


def find_doses(text: str) -> list[Dose]:
    found = []
    for match in DOSE.finditer(text):
        unit = _unit(match)
        numbers = [match.group("low"), match.group("high")] if match.group("low") else [match.group("high")]
        found.append(Dose(text=match.group(0), amounts=tuple((read_number(n), unit) for n in numbers)))
    return found


def untraced(text: str, source: str) -> list[str]:
    """The doses in `text` that `source` doesn't hold, as written. A dose is held when each of its numbers appears in
    the source with the same unit: "50 mg" is not in "150 mg", "1 g" is not in "1 garlic clove", and "200-400 mg"
    needs both ends."""
    known = {_same_amount(amount) for dose in find_doses(source) for amount in dose.amounts}
    return [dose.text for dose in find_doses(text) if not all(_same_amount(a) in known for a in dose.amounts)]


def _same_amount(amount: tuple[float, str]) -> tuple[float, str]:
    """An amount in its smallest unit, so "1 g" is held by "1000 mg" and "400 mcg" by "0.4 mg". Only weights and
    volumes convert: a teaspoon, a capsule and a drop stay as written."""
    value, unit = amount
    measure, _, per = unit.partition("/")
    if measure in _SMALLEST:
        measure, times = _SMALLEST[measure]
        value *= times
    return round(value, 3), f"{measure}/{per}" if per else measure


def cited_numbers(text: str) -> list[int]:
    return sorted({int(n) for group in CITATION.findall(text) for n in group.split(",")})


def check_doses(text: str, sources: dict[int, str], given: str = "") -> list[dict]:
    """Every dose in an answer, line by line and table row by table row, that she should check: one on a line with
    no citation ("uncited"), or one the cited source doesn't hold ("not_in_source"). `sources` maps a citation
    number to that source's text. A dose she typed herself, in `given`, needs no source."""
    problems: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for line in text.splitlines():
        if not find_doses(line):
            continue
        row = cited_numbers(line)
        for part in _cells(line):
            # A table cell that cites its own source is checked against that one. A cell without a citation takes
            # the row's, since a table often keeps its sources in a column of their own.
            cited = [sources[n] for n in (cited_numbers(part) or row) if n in sources]
            problem = "not_in_source" if cited else "uncited"
            for dose in untraced(part, "\n".join([given, *cited])):
                if (dose, problem) not in seen:
                    seen.add((dose, problem))
                    problems.append({"dose": dose, "problem": problem})
    return problems


def _cells(line: str) -> list[str]:
    """A table row's cells, or the line itself when it isn't one."""
    if not line.lstrip().startswith("|"):
        return [line]
    return [cell for cell in line.strip().strip("|").split("|") if cell.strip()]
