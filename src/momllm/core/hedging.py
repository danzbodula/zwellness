"""Catches the two things small models do around a dose: deny one they then give, and gate a source's
protocol behind a prescription the source may not require.

These are text checks only. They never add a fact, only remove a sentence that contradicts the answer's own
numbers, or a safety bullet that names no harm. Nothing here holds or reads patient data.
"""

import re

DOSE_NUMBER = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|μg|g|kg|ml|mL|IU|iu|units?)\b")
DOSE_ASK = re.compile(r"\b(?:dose|dosage|dosing|how much|mg|mcg|µg|μg|IU|units?)\b", re.IGNORECASE)

# "I don't have a specific recommended dosage … in your sources", "no dose is given in the provided texts".
# It must point at the sources, so "I don't have a dose for children" stays.
FALSE_NO_DOSE = re.compile(
    r"\b(?:i (?:don't|do not) have|we (?:don't|do not) have|there (?:is|was) no)\b[^.!?\n]{0,120}?"
    r"\b(?:dose|dosage|dosing)\b[^.!?\n]{0,120}?\b(?:in|from) (?:your|the|her) sources\b"
    r"|\bno (?:specific |standard |single )?(?:recommended )?(?:dose|dosage|dosing)\b[^.!?\n]{0,120}?"
    r"\b(?:in|from) (?:your|the|her) sources\b"
    r"|\b(?:dose|dosage|dosing)\b[^.!?\n]{0,120}?\bnot (?:detailed|given|provided|listed|specified)\b"
    r"[^.!?\n]{0,60}?\b(?:provided|these|the) (?:texts|passages|sources)\b",
    re.IGNORECASE,
)

# A prescription requirement is not a dose limit, and she is the prescriber. Only a line without a number
# is dropped; "0.2 mg/kg, physician-prescribed" keeps its number.
GATEKEEPING = re.compile(
    r"\b(?:requires?|requiring|needs?|needing)\s+(?:a\s+)?(?:physician'?s?\s+)?prescription\b"
    r"|\bphysician[- ]prescribed\b"
    r"|\b(?:consult(?:\s+with)?|see|talk to|speak (?:to|with)|check with)\s+(?:(?:a|your|their|her|the)\s+)?"
    r"(?:healthcare\s+)?(?:provider|doctor|physician|prescriber|clinician)\b"
    r"|\bdisclose\b[^.;]*\bto\s+(?:a|your|their|her|the)\s+(?:healthcare\s+)?(?:provider|doctor|physician|prescriber|clinician)\b"
    # she is the professional: "only under professional guidance" tells her nothing
    r"|\b(?:only\s+)?under\s+(?:the\s+)?(?:professional|medical|clinical|expert|practitioner'?s?)\s+(?:guidance|supervision|care)\b"
    r"|\bunder\s+the\s+(?:guidance|supervision|care)\s+of\s+(?:a|an|your)\s+(?:qualified\s+|licensed\s+|trained\s+)?"
    r"(?:healthcare\s+)?(?:professional|practitioner|provider|doctor|physician|herbalist)\b",
    re.IGNORECASE,
)

LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)]|#|\|)")
DOSE_LIMIT_LINE = re.compile(r"^\s*(?:\*\*)?\s*dose limit", re.IGNORECASE)

# A dose that is missing for one group is a real caveat; it is not the whole-answer denial this removes.
POPULATION = re.compile(
    r"\b(?:children|kids|infants?|pediatric|pregnan\w*|breastfeed\w*|nursing|elderly|renal|hepatic)\b",
    re.IGNORECASE,
)


def asks_for_dose(question: str) -> bool:
    return bool(DOSE_ASK.search(question))


def mentions_dose(text: str) -> bool:
    return bool(DOSE_NUMBER.search(text))


def drop_untraced_doses(text: str, source: str) -> str:
    """Removes any line holding an amount the source text doesn't hold."""
    squash = lambda s: re.sub(r"\s+", "", s).lower()  # noqa: E731
    known = squash(source)
    return "\n".join(line for line in text.splitlines() if all(squash(m.group(0)) in known for m in DOSE_NUMBER.finditer(line)))


def drop_false_dose_disclaimer(answer: str) -> str:
    """Removes a prose sentence that says her sources hold no dose, when the same answer gives one. Tables,
    bullets and headings are left alone, so a real caution such as "not for children" is never cut."""
    if not mentions_dose(answer):
        return answer
    kept: list[str] = []
    for line in answer.splitlines():
        if not line.strip() or LIST_LINE.match(line) or FALSE_NO_DOSE.search(line) is None:
            kept.append(line)
            continue
        sentences = re.split(r"(?<=[.!?])\s+", line)
        remaining = [s for s in sentences if not (FALSE_NO_DOSE.search(s) and not POPULATION.search(s))]
        if remaining:
            kept.append(" ".join(remaining))
        # a sentence that was the whole line leaves nothing behind, and the line goes
    return "\n".join(kept).strip()


def drop_false_dose_limit(answer: str) -> str:
    """A "Dose limit" line that only says a prescriber must authorise the treatment names no dose, so it is not a
    dose limit. A line that holds a number stays."""
    kept = [
        line
        for line in answer.splitlines()
        if not (DOSE_LIMIT_LINE.match(line) and GATEKEEPING.search(line) and not DOSE_NUMBER.search(line))
    ]
    return "\n".join(kept).strip()


BLOCK_LABEL = re.compile(r"^\s*\*\*(?:what to watch|dose limit)\*\*\s*:", re.IGNORECASE)


def drop_gatekeeping_block(answer: str) -> str:
    """Drops a whole "What to watch" block that only gates on a prescription. A block with a real dose or
    a number is left alone; the prompt already tells the model to keep the gate out of the body."""
    kept = [
        line
        for line in answer.splitlines()
        if not (BLOCK_LABEL.match(line) and GATEKEEPING.search(line) and not DOSE_NUMBER.search(line))
    ]
    return "\n".join(kept).strip()


# ", so you must check with your healthcare provider before adding it": the clause goes, the fact before it stays.
REFERRAL_CLAUSE = re.compile(
    r",?\s*(?:(?:so|and|but)\s+)?(?:you\s+)?(?:must|should|need to|always)\s+"
    r"(?:consult(?:\s+with)?|talk to|speak (?:to|with)|check with)\s+(?:(?:a|your|their|her|the)\s+)?"
    r"(?:healthcare\s+)?(?:provider|doctor|physician|prescriber|clinician)\b[^.!?\[\n]*?(?=\s*(?:[.!?\[\n]|$))",
    re.IGNORECASE,
)


def drop_referral_clause(answer: str) -> str:
    """Takes "you must consult your doctor" out of an answer's sentences. She is the practitioner. A clause giving an
    amount stays."""
    return REFERRAL_CLAUSE.sub(lambda m: m.group(0) if DOSE_NUMBER.search(m.group(0)) else "", answer)


def drop_gatekeeping(note: str) -> str:
    """Removes the sentence that only says a prescriber must authorise the treatment. She is the prescriber,
    and that sentence is not a caution about the treatment. A clause with a number stays, and so does the
    rest of a bullet that holds a real caution."""
    kept: list[str] = []
    for line in note.splitlines():
        if line.lstrip().startswith("|") or not GATEKEEPING.search(line) or DOSE_NUMBER.search(line):
            kept.append(line)
            continue
        marker = re.match(r"^\s*([-*•]|\d+[.)])\s+", line)
        remaining = [s for s in re.split(r"(?<=[.!?;])\s+", line) if not GATEKEEPING.search(s)]
        if not remaining:
            continue
        body = " ".join(remaining).strip()
        if marker and not re.match(r"^\s*(?:[-*•]|\d+[.)])\s+", body):
            body = f"{marker.group(1)} {body}"
        kept.append(body)
    return "\n".join(kept).strip()
