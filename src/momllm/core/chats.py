"""Her conversations, kept so she can come back to one, as Claude keeps chats.

Questions can mention a client, so chats live inside patient-notes and inherit its lock. Nothing here is logged.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from momllm.core.errors import NotFound

SCHEMA = """
create table if not exists chats (
    id text primary key,
    title text not null,
    created_at text not null,
    updated_at text not null
);
create table if not exists turns (
    id text primary key,
    chat_id text not null references chats(id) on delete cascade,
    question text not null,
    answer text not null,
    created_at text not null
);
"""
CHAT_ID = re.compile(r"^ch-[0-9a-f]{12}$")
MAX_TITLE = 60


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def tidy_title(text: str) -> str:
    """A short name in sentence case, without quotes or a closing period."""
    line = (text.strip().splitlines() or [""])[0]
    line = re.sub(r"^[#*\s\"'“”‘’]+|[\"'“”‘’.!?\s]+$", "", line)
    line = line[:MAX_TITLE].rstrip()
    return line[:1].upper() + line[1:] if line else ""


class ChatStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("pragma foreign_keys = on")
        return db

    def create(self, title: str) -> str:
        chat_id = f"ch-{secrets.token_hex(6)}"
        now = _now()
        with closing(self._connect()) as db, db:
            db.execute("insert into chats values (?, ?, ?, ?)", (chat_id, tidy_title(title) or "New chat", now, now))
        return chat_id

    def list(self) -> list[dict]:
        """Newest first: titles and times only."""
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute("select id, title, updated_at from chats order by updated_at desc")]

    def get(self, chat_id: str) -> dict:
        with closing(self._connect()) as db:
            chat = db.execute("select * from chats where id = ?", (chat_id,)).fetchone() if CHAT_ID.match(chat_id) else None
            if chat is None:
                raise NotFound("That chat doesn't exist.")
            turns = db.execute("select * from turns where chat_id = ? order by created_at, rowid", (chat_id,)).fetchall()
        return dict(chat) | {
            "turns": [{"id": t["id"], "question": t["question"], "answer": json.loads(t["answer"]), "created_at": t["created_at"]} for t in turns]
        }

    def history(self, chat_id: str, limit: int) -> list[dict]:
        """The last few questions and answers, for follow-ups."""
        turns = self.get(chat_id)["turns"][-limit:] if limit else []
        return [{"question": t["question"], "answer": t["answer"].get("answer", "")} for t in turns]

    def add_turn(self, chat_id: str, question: str, answer: dict) -> dict:
        self.get(chat_id)
        turn = {"id": f"t-{secrets.token_hex(6)}", "question": question, "answer": answer, "created_at": _now()}
        with closing(self._connect()) as db, db:
            db.execute(
                "insert into turns values (?, ?, ?, ?, ?)",
                (turn["id"], chat_id, question, json.dumps(answer), turn["created_at"]),
            )
            db.execute("update chats set updated_at = ? where id = ?", (turn["created_at"], chat_id))
        return turn

    def set_expansion(self, chat_id: str, turn_id: str, text: str) -> dict:
        """Stores the long "whole protocol" reading on its turn, so it is still there when she comes back."""
        self.get(chat_id)
        with closing(self._connect()) as db, db:
            row = db.execute(
                "select answer from turns where id = ? and chat_id = ?", (turn_id, chat_id)
            ).fetchone()
            if row is None:
                raise NotFound("That answer doesn't exist.")
            answer = json.loads(row["answer"]) | {"web_expanded": text}
            db.execute("update turns set answer = ? where id = ?", (json.dumps(answer), turn_id))
        return self.get(chat_id)

    def rename(self, chat_id: str, title: str) -> dict:
        title = tidy_title(title)
        if not title:
            raise NotFound("A chat needs a name.")
        self.get(chat_id)
        with closing(self._connect()) as db, db:
            db.execute("update chats set title = ? where id = ?", (title, chat_id))
        return self.get(chat_id)

    def delete(self, chat_id: str) -> None:
        self.get(chat_id)
        with closing(self._connect()) as db, db:
            db.execute("delete from turns where chat_id = ?", (chat_id,))
            db.execute("delete from chats where id = ?", (chat_id,))
