"""The "Safety and evidence" note, fitted to what the answer recommends. No network code, no model calls.

A model writes its note from the passages it read, so on its own the note can caution about herbs the answer never
names (black cohosh in an answer about Kidney Yin), stay empty while the answer recommends three supplements, or say
something wrong about a well-known risk. This keeps the note about the answer:
- a bullet that names a known herb or nutrient the answer doesn't name is dropped;
- an "Evidence" bullet, and one that only restates a use or a dose with no risk in it, is dropped;
- each herb or nutrient the answer names gets its standard caution from config\\herb_cautions.toml, with one slot
  kept for each before the model's own bullets fill the rest;
- at most MAX_BULLETS bullets, the constitution's two to four.
"""

import re

from momllm.core.protocols import HARM

MAX_BULLETS = 4
KIND = re.compile(r"^\s*[-*•]\s*\*\*([^*]+)\*\*(?:\s*:\s*\*\*([^*]+)\*\*)?")  # also "**Iron**: **Dose limit**:"
SAYS_NOTHING = re.compile(  # "No passage specifies a maximum safe dose" warns of nothing
    r"\bno (?:passages?|sources?|pages?|specific)\b|\bnone specified\b|\bnot (?:specified|provided|stated|listed|mentioned)\b", re.IGNORECASE
)
RISK_KINDS = ("interaction", "pregnancy", "contraindication")  # the constitution's kinds of caution, bar dose limit
STATES_A_LIMIT = re.compile(
    r"\b(?:under|over \d|above|beyond|up to|at most|no more|large|high|long)\b(?! \d+[–-]\d+ weeks)", re.IGNORECASE
)
MORE_HARM = re.compile(  # risks HARM, written for protocol columns, doesn't list
    r"serotonin|\bssris?\b|\bsnris?\b|\bmaois?\b|bipolar|mania|contracept|birth control|immunosupp|diuretic|digoxin|"
    r"photosens|(?:estrogen|hormone)-sensitive",
    re.IGNORECASE,
)


def _names(text: str, aliases: list[str]) -> bool:
    lowered = text.lower()
    return any(re.search(rf"\b{re.escape(a.lower())}\b", lowered) for a in aliases)


def _named(answer: str, herbs: list[dict]) -> list[dict]:
    return [h for h in herbs if _names(answer, h["aliases"])]


def _standard(herb: dict, covered: str) -> list[str]:
    return [
        f"- **{c['kind']}** ({herb['name']}): General knowledge: {c['text']}."
        for c in herb["cautions"]
        if not any(word in covered for word in c["check"])
    ]


def _is_risk(line: str, kind: str) -> bool:
    """A "Dose limit" bullet must state a limit: "used at 500 mg twice a day" is a dose, not a caution."""
    if kind.lower().startswith("dose limit") and STATES_A_LIMIT.search(line):
        return True
    return kind.lower().startswith(RISK_KINDS) or bool(HARM.search(line) or MORE_HARM.search(line))


def _covered(herb: dict, kept: list[str], everything: list[dict]) -> str:
    """The bullets that speak for this herb: ones naming it, or naming no herb at all. A serotonin warning about
    5-HTP says nothing about St John's wort."""
    return (
        " ".join(
            line for line in kept if _names(line, herb["aliases"]) or not any(_names(line, h["aliases"]) for h in everything)
        )
        .lower()
        .replace("-", " ")  # "blood-pressure" covers a check for "blood pressure"
    )


def fit_safety_note(answer: str, note: str, herbs: list[dict], known: list[dict] | None = None) -> str:
    """The note, kept to the answer's own herbs and topped up with their standard cautions.

    `herbs` holds the cautions; `known` adds more names (the reference's entries) used only to spot a bullet about
    something the answer doesn't name."""
    everything = [*herbs, *(known or [])]
    named = _named(answer, herbs)
    kept: list[str] = []
    for line in note.splitlines():
        if not line.strip():
            continue
        match = KIND.match(line)
        kind = (match.group(2) or match.group(1)).strip() if match else ""
        if kind.lower().startswith("evidence") or SAYS_NOTHING.search(line):
            continue
        if not _is_risk(line, kind):  # a use or a dose, not a risk
            continue
        mentions = [h for h in everything if _names(line, h["aliases"])]
        if mentions and not any(_names(answer, h["aliases"]) for h in mentions):
            continue  # about an herb the answer doesn't recommend
        kept.append(line)

    reserved: list[str] = []  # the first standard caution for each named herb not already covered
    extra: list[str] = []
    for herb in named:
        found = _standard(herb, _covered(herb, kept, everything))
        if found:
            reserved.append(found[0])
            extra += found[1:]
    reserved = reserved[: MAX_BULLETS - 1 if kept else MAX_BULLETS]  # a cautions list never fully displaces her sources
    room = MAX_BULLETS - len(reserved)
    final = kept[:room] + reserved
    final += extra[: MAX_BULLETS - len(final)]
    return "\n".join(final)
