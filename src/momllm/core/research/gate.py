"""The outbound gate. A query must look like a generic topic before anyone can approve it."""

import re

from momllm.core.errors import NotAllowed

EMAIL = re.compile(r"\S+@\S+")
DATE = re.compile(r"\b\d{1,4}[/-]\d{1,2}(?:[/-]\d{1,4})?\b")
# Letters and digits together are names, such as B12, D3, CoQ10 and omega-3. Bare numbers aren't.
BARE_NUMBER = re.compile(r"(?<![A-Za-z0-9-])\d+(?:[.,]\d+)?(?![A-Za-z0-9])")
UNIT_VALUE = re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|ng|pg|ml|dl|iu|mmol|nmol|%)", re.IGNORECASE)
PATIENT_WORDS = re.compile(
    r"\b(?:my|her|his|client|clients|patient|patients|mrs?|ms|dob|born|years?\s+old)\b", re.IGNORECASE
)


def check_query(query: str, max_words: int) -> str:
    """Returns the cleaned query, or refuses it. The checks are a backstop, not the main protection."""
    cleaned = " ".join(query.split())
    if not cleaned:
        raise NotAllowed("A search needs a topic.")
    if len(cleaned.split()) > max_words:
        raise NotAllowed(f"Searches are limited to {max_words} words. Use a short topic.")
    checks = [
        (EMAIL, "an email address"),
        (DATE, "a date"),
        (UNIT_VALUE, "a measured value"),
        (BARE_NUMBER, "a number"),
        (PATIENT_WORDS, "words about a person"),
    ]
    for pattern, what in checks:
        if pattern.search(cleaned):
            raise NotAllowed(f"Searches can only be generic topics, and this one has {what} in it.")
    return cleaned
