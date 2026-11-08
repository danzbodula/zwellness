"""The words of a question and how much each one matters, for ranking passages and deciding coverage.

A word that's rare in the library says more about what a question is about than a common one, so it weighs more.
A word found nowhere weighs the most, so a question about it isn't covered however many common words match.
"""

import math
import re
from collections.abc import Callable

from momllm.config import TermSettings

STOP = set(
    """a about after all also an and any are as at be been being but by can could did do does for from had has have
    how i if in into is it its may might more most my no not of on or our should so some such than that the their
    them then there these they this those to too use used using very was we were what when where which while who
    why will with would you your help helps work works watch""".split()
)
PREFIX_MIN = 5  # shorter words must match whole, or "sage" would match "dosage"
# Words are weighed as if the library also held this many passages without them. In a small library, such as
# one with only a single topic researched so far, the topic's own words would otherwise weigh almost nothing.
BASELINE_PASSAGES = 1000


def query_terms(question: str) -> list[str]:
    seen: list[str] = []
    for word in re.findall(r"\w+", question.lower()):
        if len(word) > 2 and word not in STOP and word not in seen:
            seen.append(word)
    return seen


def stem(word: str) -> str:
    """A rough stem, so "adrenals" also finds "adrenal" and "herbs" finds "herbal"."""
    return re.sub(r"(ing|ies|es|s|ed)$", "", word)[:7]


def _fts(form: str) -> str:
    root = stem(form)
    return f'"{root}"*' if len(root) >= PREFIX_MIN else f'"{form}"'


def _pattern(form: str) -> re.Pattern:
    root = stem(form)
    if len(root) >= PREFIX_MIN:
        return re.compile(rf"\b{re.escape(root)}")
    return re.compile(rf"\b{re.escape(form)}(s|es)?\b")


class Terms:
    """A question's words, their other spellings, and their weights in one index."""

    def __init__(self, question: str, config: TermSettings | None = None) -> None:
        self.config = config or TermSettings()
        self.words = query_terms(question)
        self.forms = {w: [w, *self.config.spellings.get(w, [])] for w in self.words}
        self._patterns = {w: [_pattern(f) for f in forms] for w, forms in self.forms.items()}
        self.weights = {w: self._scale(w) for w in self.words}

    def _scale(self, word: str) -> float:
        """Framing words, like "actions" or "dose", say what kind of answer is wanted, not what it's about."""
        return self.config.framing_weight if word in self.config.framing else 1.0

    def match(self) -> str:
        """An FTS5 query that finds a passage holding any form of any word."""
        return " OR ".join(_fts(f) for forms in self.forms.values() for f in forms)

    def weigh(self, count: Callable[[str], int], total: int) -> None:
        """Rarer words weigh more. `count` gives how many passages hold an FTS5 query."""
        for word, forms in self.forms.items():
            found = sum(count(_fts(f)) for f in forms)
            self.weights[word] = self._scale(word) * math.log((total + BASELINE_PASSAGES + 1) / (found + 0.5))

    def share(self, text: str) -> float:
        """How much of the question's weight this text holds, from 0 to 1."""
        return self._held(text, self.words)

    def subject_share(self, text: str) -> float:
        """How much of the question's subject this text holds: its words other than framing words.

        In "chamomile's main actions and energetics", the subject is chamomile. An old herbal's camomile entry holds
        all of it, though it never says "energetics". A question with no subject words falls back to `share`.
        """
        subject = [w for w in self.words if w not in self.config.framing]
        return self._held(text, subject or self.words)

    def subject_matches(self, text: str) -> list[str]:
        """The subject words this text holds, so a caller can tell a page about "chronic" from a page about
        chronic constipation. Framing words are not counted unless the question has no subject words."""
        subject = [w for w in self.words if w not in self.config.framing] or self.words
        text = text.lower()
        return [w for w in subject if any(p.search(text) for p in self._patterns[w])]

    def _held(self, text: str, words: list[str]) -> float:
        total = sum(self.weights[w] for w in words)
        if not total:
            return 0.0
        text = text.lower()
        held = sum(self.weights[w] for w in words if any(p.search(text) for p in self._patterns[w]))
        return held / total


def bucket(share: float) -> float:
    """Shares this close count as equal, so the next ranking signal decides between them."""
    return round(share * 10) / 10
