"""Small text checks about doses: whether a question asks for one, whether a text gives one, and a client
handout's amounts checked against the answer it was written from. Nothing here holds or reads patient data.
"""

import re

from momllm.core.doses import find_doses, untraced

DOSE_ASK = re.compile(r"\b(?:dose|dosage|dosing|how much|mg|mcg|µg|μg|IU|units?)\b", re.IGNORECASE)


def asks_for_dose(question: str) -> bool:
    return bool(DOSE_ASK.search(question))


def mentions_dose(text: str) -> bool:
    return bool(find_doses(text))


def drop_untraced_doses(text: str, source: str) -> str:
    """Removes any line holding an amount the source text doesn't hold."""
    return "\n".join(line for line in text.splitlines() if not untraced(line, source))


# There is no function here that takes a sentence out of an answer or its safety note, on purpose (ARCHITECTURE.md,
# D35): not a referral, a "see the prescriber", a prescription requirement or a "no dose in your sources". Several
# once did, and one cut "Clients on warfarin should talk to their prescriber about INR monitoring when adding
# ginkgo" down to "Clients on warfarin."
