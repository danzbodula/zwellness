"""The starter reference (config\\reference.toml): usual doses and energetics for common herbs and nutrients.

It is shown on the dose card only, with the herb cautions, until she has reviewed it (ARCHITECTURE.md, D35). It is
never sent to the model as a source and never added to an answer. No network code, no model calls.
"""

import re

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


# There is no function here that adds a dose to an answer, or that turns an entry into a source for the model, on
# purpose (ARCHITECTURE.md, D35). One once did, and put St John's wort's usual dose under answers saying not to
# combine it with sertraline.
