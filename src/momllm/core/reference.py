"""The starter reference (config\\reference.toml): usual doses and energetics for common herbs and nutrients.

When a question names one of them, its entry becomes a numbered passage beside her own sources, so a dose in the
answer is cited. Her books and saved pages still come first; this only fills the most common gap, a missing dose.
No network code, no model calls.
"""

import re

from momllm.core.library import Passage

MAX_ENTRIES = 3  # a question naming more herbs than this gets the first three, to keep prompts near 8K tokens


# "kidney" alone is not here: kidney disease is not a TCM question, and "kidney yin" already matches on yin.
TCM_FRAMING = re.compile(r"\b(tcm|chinese medicine|pattern|qi|yin|yang|spleen|damp|formula)\b", re.IGNORECASE)


def _hit(text: str, phrase: str) -> int | None:
    """Where a whole word or phrase occurs, plural included. "dha" must not match "dhatu"."""
    match = re.search(rf"\b{re.escape(phrase.lower())}(?:e?s)?\b", text)
    return match.start() if match else None


HAS_AMOUNT = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|g|ml|iu|hdu|pills?|capsules?|teaspoons?|tsp|cups?)\b", re.IGNORECASE)
NOT_ADVISED = re.compile(r"\b(?:avoid|never|not for|do not|don't)\b", re.IGNORECASE)
DOSE_LABEL = re.compile(r"^(Usual dose[^:]*|Dose follows the product|Maintenance): ")


def dose_cards(entries: list[dict], herbs: list[dict]) -> list[dict]:
    """The dose lookup: every reference entry with its standard cautions, A to Z."""

    def cautions(entry: dict) -> list[dict]:
        names = {a.lower() for a in entry["aliases"]}
        found = next((h for h in herbs if names & {a.lower() for a in h["aliases"]}), None)
        return [{"kind": c["kind"], "text": c["text"]} for c in found["cautions"]] if found else []

    return sorted(
        (
            {"name": e["name"], "aliases": e["aliases"], "topics": e.get("topics", []), "text": e["text"], "cautions": cautions(e)}
            for e in entries
        ),
        key=lambda card: card["name"].lower(),
    )


def usual_dose(text: str) -> str:
    """The sentence of a reference entry that gives its dose."""
    for sentence in re.split(r"(?<=\.)\s+(?=[A-Z])", text):
        if DOSE_LABEL.match(sentence):
            return DOSE_LABEL.sub("", sentence)
    return ""


def add_missing_doses(answer: str, passages: list[Passage], entries: list[dict], start: int = 1) -> str:
    """When the answer names something from the reference without its dose, adds the dose, cited. A small model often
    lists "inositol, NAC, berberine" and leaves the numbers in the source; the number is why she asked. Something the
    answer tells her to avoid gets no dose. `passages` is numbered from `start`."""
    by_name = {e["name"]: e for e in entries}
    lines = answer.splitlines()
    missing: list[str] = []
    for number, passage in enumerate(passages, start):
        entry = by_name.get(passage.section) if passage.shelf == "Reference" else None
        dose = usual_dose(entry["text"]) if entry else ""
        if not dose:
            continue
        naming = [line for line in lines if any(_hit(line.lower(), alias) is not None for alias in entry["aliases"])]
        if naming and not any(HAS_AMOUNT.search(line) or NOT_ADVISED.search(line) for line in naming):
            missing.append(f"- **{entry['name']}**: {dose} [{number}]")
    return f"{answer}\n\n**Usual doses**\n" + "\n".join(missing) if missing else answer


def reference_passages(question: str, entries: list[dict], label: str, by_condition: bool = True) -> list[Passage]:
    """The entries a question names, in the order it names them, then the entries for a condition it names (natural
    approaches for PCOS brings inositol, berberine and NAC). A TCM formula comes by condition only when the question
    is framed in TCM terms, so an insomnia question doesn't get a formula unasked. Search mode passes
    by_condition=False: a named herb's dose can settle a question, but a condition needs the web searched."""
    lowered = question.lower()
    tcm = bool(TCM_FRAMING.search(question))
    named: list[tuple[int, dict]] = []
    by_topic: list[tuple[int, dict]] = []
    for entry in entries:
        hits = [h for a in entry["aliases"] if (h := _hit(lowered, a)) is not None]
        if hits:
            named.append((min(hits), entry))
            continue
        if not by_condition or (entry.get("tradition") == "tcm" and not tcm):
            continue
        topics = [h for t in entry.get("topics", []) if (h := _hit(lowered, t)) is not None]
        if topics:
            by_topic.append((min(topics), entry))
    named.sort(key=lambda pair: pair[0])
    by_topic.sort(key=lambda pair: (pair[1].get("tradition") != "tcm" if tcm else 0, pair[0]))
    found = named + by_topic
    return [
        Passage(
            title=f"{entry['name']} (Z Wellness reference)",
            page="",
            section=entry["name"],
            text=f"{entry['name']}. {entry['text']}",
            similarity=1.0,
            shelf="Reference",
            evidence=label,
            match=1.0,
            subject=1.0,
        )
        for _, entry in found[:MAX_ENTRIES]
    ]
