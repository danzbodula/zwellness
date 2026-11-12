"""Her corrections. They outrank every source, and she can see, change and delete them."""

from __future__ import annotations

import re
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from momllm.config import TermSettings
from momllm.core.errors import NotFound
from momllm.core.terms import query_terms, stem

SCHEMA = """
create table if not exists corrections (
    id text primary key,
    topic text not null,
    wrong text not null,
    correct text not null,
    protocol text,
    created_at text not null
);
"""
LIMIT = 5
SIMILAR = 0.5  # share of the shorter correction's meaningful words the two have in common
MIN_SIMILAR_WORDS = 2
# Words that appear across every topic, so they can't decide whether a correction applies. The question words
# ("what", "does", "with") and the framing words ("dose", "safe", "clients") are left out as well: see `_keys`.
GENERIC = {
    "always", "avoid", "before", "build", "check", "consider", "daily", "diet", "first", "give", "high", "interactions",
    "labs", "lifestyle", "limit", "low", "never", "patient", "patients", "prefer", "remember", "research", "root",
    "slowly", "start", "suggest", "supplement", "supplements",
}  # fmt: skip


def _keys(text: str, terms: TermSettings) -> set[str]:
    """What a text is about, as comparable keys: its subject words, each under one spelling and stemmed, so
    "liquorice" meets "licorice" and "adrenals" meets "adrenal". Three-letter names such as NAC count."""
    text = " ".join(text.lower().replace("’", "'").split())
    keys = set()
    # A name of several words that config\terms.toml groups ("St John's wort" with "SJW") is one key, and its
    # separate words are not: "John" and "wort" alone don't call it up.
    for form in sorted((f for f in terms.spellings if " " in f), key=len, reverse=True):
        whole = re.compile(rf"(?<!\w){re.escape(form)}(?!\w)")
        if whole.search(text):
            keys.add(_key(form, terms))
            text = whole.sub(" ", text)
    for word in query_terms(text):
        if word not in GENERIC and word not in terms.framing:
            keys.add(_key(word, terms))
    return keys


def _key(form: str, terms: TermSettings) -> str:
    """One key for every spelling in a group. A single word is stemmed; a name of several words is kept whole."""
    first = min([form, *terms.spellings.get(form, [])])
    return first if " " in first else stem(first)


class CorrectionStore:
    def __init__(self, path: Path, terms: TermSettings | None = None) -> None:
        self.path = path
        self.terms = terms or TermSettings()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def add(self, correct: str, wrong: str = "", topic: str = "", protocol: str | None = None) -> dict:
        """Remembers a correction. The same words for the same topic and protocol are kept once."""
        said = " ".join(correct.lower().split())
        for existing in self.list():
            if (
                " ".join(existing["correct"].lower().split()) == said
                and existing["topic"] == topic
                and existing["protocol"] == protocol
            ):
                return existing
        item = {
            "id": f"c-{secrets.token_hex(6)}",
            "topic": topic,
            "wrong": wrong,
            "correct": correct,
            "protocol": protocol,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        with closing(self._connect()) as db, db:
            db.execute(
                "insert into corrections values (:id, :topic, :wrong, :correct, :protocol, :created_at)", item
            )
        return item

    def list(self) -> list[dict]:
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute("select * from corrections order by created_at")]

    def similar(self, text: str) -> list[dict]:
        """Corrections that say much the same thing, so she can change one instead of adding a near-copy."""
        wanted = _keys(text, self.terms)
        if not wanted:
            return []
        found = []
        for item in self.list():
            words = _keys(f"{item['correct']} {item['topic']}", self.terms)
            shared = len(wanted & words)
            # Against the shorter of the two, so a short correction still matches a longer one saying the same.
            if words and shared >= MIN_SIMILAR_WORDS and shared / min(len(wanted), len(words)) >= SIMILAR:
                found.append(item)
        return found

    def update(self, correction_id: str, correct: str, wrong: str | None = None) -> dict:
        with closing(self._connect()) as db, db:
            changed = db.execute(
                "update corrections set correct = ?, wrong = coalesce(?, wrong) where id = ?",
                (correct, wrong, correction_id),
            ).rowcount
        if not changed:
            raise NotFound("That correction doesn't exist.")
        return next(c for c in self.list() if c["id"] == correction_id)

    def delete(self, correction_id: str) -> None:
        with closing(self._connect()) as db, db:
            if not db.execute("delete from corrections where id = ?", (correction_id,)).rowcount:
                raise NotFound("That correction doesn't exist.")

    def relevant(self, text: str) -> list[dict]:
        """Finds the corrections that apply here: those sharing a subject word with the text. A correction with a
        topic applies only to that topic; one without is matched on its own words."""
        wanted = _keys(text, self.terms)
        scored = []
        for item in self.list():
            about = item["topic"] or f"{item['wrong']} {item['correct']}"
            overlap = len(wanted & _keys(about, self.terms))
            if overlap:
                scored.append((overlap, item["created_at"], item))
        scored.sort(key=lambda s: s[:2], reverse=True)
        return [item for _, _, item in scored[:LIMIT]]


def corrections_shown(items: list[dict]) -> list[dict]:
    """The corrections behind an answer, in her own words, for the app to show beside it."""
    return [{"id": item["id"], "correct": item["correct"]} for item in items]


def corrections_block(items: list[dict]) -> str:
    if not items:
        return ""
    lines = ["The practitioner has corrected you before. These outrank every source:"]
    for item in items:
        wrong = f" Wrong: {item['wrong']}." if item["wrong"] else ""
        topic = f"On {item['topic']}:" if item["topic"] else "Correction:"
        lines.append(f"- {topic}{wrong} Correct: {item['correct']}")
    return "\n".join(lines)
