"""Her corrections. They outrank every source, and she can see, change and delete them."""

from __future__ import annotations

import re
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from momllm.core.errors import NotFound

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
MIN_WORD = 4
LIMIT = 5
MIN_UNTOPICAL_OVERLAP = 2
SIMILAR = 0.5  # share of the shorter correction's meaningful words the two have in common
MIN_SIMILAR_WORDS = 2
# Words that appear across every topic, so they can't decide whether a correction applies.
GENERIC = {
    "about", "always", "build", "consider", "diet", "dose", "dosing", "help", "herb", "herbal", "herbs",
    "interactions", "labs", "lifestyle", "patient", "patients", "practitioner", "protocol", "research",
    "root", "safety", "slowly", "start", "supplement", "supplements", "support", "treatment", "with",
}  # fmt: skip


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) >= MIN_WORD and w not in GENERIC}


class CorrectionStore:
    def __init__(self, path: Path) -> None:
        self.path = path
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
        wanted = _words(text)
        if not wanted:
            return []
        found = []
        for item in self.list():
            words = _words(f"{item['correct']} {item['topic']}")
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
        """Finds the corrections that apply here. A correction with a topic applies only to that topic."""
        wanted = _words(text)
        scored = []
        for item in self.list():
            if item["topic"]:
                overlap = len(wanted & _words(item["topic"]))
            else:
                overlap = len(wanted & _words(f"{item['wrong']} {item['correct']}"))
                overlap = overlap if overlap >= MIN_UNTOPICAL_OVERLAP else 0
            if overlap:
                scored.append((overlap, item["created_at"], item))
        scored.sort(key=lambda s: s[:2], reverse=True)
        return [item for _, _, item in scored[:LIMIT]]


def corrections_block(items: list[dict]) -> str:
    if not items:
        return ""
    lines = ["The practitioner has corrected you before. These outrank every source:"]
    for item in items:
        wrong = f" Wrong: {item['wrong']}." if item["wrong"] else ""
        topic = f"On {item['topic']}:" if item["topic"] else "Correction:"
        lines.append(f"- {topic}{wrong} Correct: {item['correct']}")
    return "\n".join(lines)
