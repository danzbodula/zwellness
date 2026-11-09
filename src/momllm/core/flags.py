"""Finds words she should check. Nothing here ever changes a word silently."""

import re
from difflib import SequenceMatcher, get_close_matches
from pathlib import Path

from momllm.core.notes import Flag

TOKEN = re.compile(r"\S+")
DOSE = re.compile(
    # "90 mg/dL" is a lab level, not an amount to take; "5 mg/kg" is still a dose.
    r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|g|kg|ml|mL|l|iu|drops?|tsp|tbsp|caps?|capsules?|tablets?)\b(?!\s?/\s?(?:dl|ml|l)\b)",
    re.IGNORECASE,
)
MIN_AGREEMENT = 0.6
MIN_LIST_WORD = 5
NEAR_MATCH = 0.82


def normalize(token: str) -> str:
    """Case and trailing punctuation don't count as disagreement. Digits and decimals do."""
    return token.lower().strip(".,;:!?()\"'")


def _unclear(first: list[str], second: list[str]) -> str:
    return f"[unclear: {' '.join(first) or '(nothing)'} / {' '.join(second) or '(nothing)'}]"


def merge_readings(first: str, second: str) -> tuple[str, list[Flag]]:
    """Builds the draft from the first reader, marking every disagreement as [unclear]."""
    spans = list(TOKEN.finditer(first))
    first_tokens = [s.group() for s in spans]
    second_tokens = TOKEN.findall(second)
    matcher = SequenceMatcher(
        None,
        [normalize(t) for t in first_tokens],
        [normalize(t) for t in second_tokens],
        autojunk=False,
    )

    parts: list[str] = []
    flags: list[Flag] = []
    cursor = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        a, b = first_tokens[i1:i2], second_tokens[j1:j2]
        start = spans[i1].start() if i1 < len(spans) else len(first)
        end = spans[i2 - 1].end() if i2 > i1 else start
        parts.append(first[cursor:start])
        marker = _unclear(a, b)
        parts.append(marker + (" " if i1 == i2 else ""))
        cursor = end
        flags.append(Flag(word=" ".join(a) or "(missing)", reason="readers_disagree", detail=" ".join(b)))
    parts.append(first[cursor:])

    if first_tokens and second_tokens and matcher.ratio() < MIN_AGREEMENT:
        flags.insert(0, Flag(word="(whole page)", reason="readers_disagree_widely"))
    return "".join(parts), flags


def low_probability_words(tokens: list[tuple[str, float]], threshold: float) -> list[Flag]:
    """Joins model tokens into words, and flags words holding any low-probability token."""
    flags: list[Flag] = []
    word = ""
    lowest = 1.0

    def finish() -> None:
        nonlocal word, lowest
        if word.strip() and lowest < threshold:
            flags.append(Flag(word=word.strip(), reason="low_probability", detail=f"{lowest:.2f}"))
        word, lowest = "", 1.0

    for text, probability in tokens:
        if text[:1].isspace():
            finish()
        word += text
        lowest = min(lowest, probability)
        if text[-1:].isspace():
            finish()
    finish()
    return flags


def load_word_list(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip().lower() for line in lines if line.strip() and not line.startswith("#")]


def near_matches(text: str, word_list: list[str]) -> list[Flag]:
    """Flags words close to a known herb or medication. The suggestion is only ever shown."""
    known = {part for entry in word_list for part in entry.split()}
    flags: list[Flag] = []
    seen: set[str] = set()
    for token in TOKEN.findall(text):
        word = normalize(token)
        if len(word) < MIN_LIST_WORD or not word.isalpha() or word in known or word in seen:
            continue
        seen.add(word)
        close = get_close_matches(word, known, n=1, cutoff=NEAR_MATCH)
        if close:
            flags.append(Flag(word=word, reason="near_match", detail=close[0]))
    return flags


def doses(text: str) -> list[Flag]:
    return [Flag(word=m.group(), reason="dose") for m in DOSE.finditer(text)]
