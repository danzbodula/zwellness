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

from momllm.core.errors import NotAllowed, NotFound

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
create table if not exists pending (
    id text primary key,
    chat_id text not null references chats(id) on delete cascade,
    question text not null,
    mode text not null,
    state text not null,
    error text not null default '',
    created_at text not null
);
"""
WORKING = "working"
FAILED = "failed"
INTERRUPTED = "interrupted"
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
            rows = db.execute(
                "select id, title, updated_at, exists(select 1 from pending p where p.chat_id = chats.id and p.state = ?)"
                " as working from chats order by updated_at desc",
                (WORKING,),
            )
            return [dict(r) | {"working": bool(r["working"])} for r in rows]

    def get(self, chat_id: str) -> dict:
        with closing(self._connect()) as db:
            chat = db.execute("select * from chats where id = ?", (chat_id,)).fetchone() if CHAT_ID.match(chat_id) else None
            if chat is None:
                raise NotFound("That chat doesn't exist.")
            turns = db.execute("select * from turns where chat_id = ? order by created_at, rowid", (chat_id,)).fetchall()
            pending = db.execute("select * from pending where chat_id = ? order by created_at, rowid", (chat_id,)).fetchall()
        finished = [{"id": t["id"], "question": t["question"], "answer": json.loads(t["answer"]), "created_at": t["created_at"]} for t in turns]
        return dict(chat) | {
            "turns": finished,
            "checking": any(t["answer"].get("vetting", {}).get("state") == WORKING for t in finished),
            "pending": [
                {"id": w["id"], "question": w["question"], "mode": w["mode"], "state": w["state"], "error": w["error"], "created_at": w["created_at"]}
                for w in pending
            ],
            "working": any(w["state"] == WORKING for w in pending),
        }

    def history(self, chat_id: str, limit: int) -> list[dict]:
        """The last few questions and answers, for follow-ups."""
        turns = self.get(chat_id)["turns"][-limit:] if limit else []
        return [{"question": t["question"], "answer": t["answer"].get("answer", "")} for t in turns]

    def add_turn(self, chat_id: str, question: str, answer: dict) -> dict:
        self.get(chat_id)
        with closing(self._connect()) as db, db:
            return self._insert_turn(db, f"t-{secrets.token_hex(6)}", chat_id, question, answer)

    @staticmethod
    def _insert_turn(db: sqlite3.Connection, turn_id: str, chat_id: str, question: str, answer: dict) -> dict:
        turn = {"id": turn_id, "question": question, "answer": answer, "created_at": _now()}
        db.execute(
            "insert into turns values (?, ?, ?, ?, ?)",
            (turn_id, chat_id, question, json.dumps(answer), turn["created_at"]),
        )
        db.execute("update chats set updated_at = ? where id = ?", (turn["created_at"], chat_id))
        return turn

    # ---- A question whose answer is still being written. It is saved here first, so she can leave and come back.

    def start_turn(self, chat_id: str, question: str, mode: str) -> str:
        """Records the question the moment she asks. One at a time per chat; a question replaces an earlier failed one."""
        self.get(chat_id)
        turn_id, now = f"t-{secrets.token_hex(6)}", _now()
        with closing(self._connect()) as db, db:
            if db.execute("select 1 from pending where chat_id = ? and state = ?", (chat_id, WORKING)).fetchone():
                raise NotAllowed("This chat is still working on your last question.")
            db.execute("delete from pending where chat_id = ?", (chat_id,))
            db.execute(
                "insert into pending (id, chat_id, question, mode, state, created_at) values (?, ?, ?, ?, ?, ?)",
                (turn_id, chat_id, question, mode, WORKING, now),
            )
            db.execute("update chats set updated_at = ? where id = ?", (now, chat_id))
        return turn_id

    def is_working(self, turn_id: str) -> bool:
        """False once the chat is deleted, so a queued answer doesn't spend the GPU on it."""
        with closing(self._connect()) as db:
            return db.execute("select 1 from pending where id = ? and state = ?", (turn_id, WORKING)).fetchone() is not None

    def finish_turn(self, turn_id: str, answer: dict) -> bool:
        """Turns the waiting question into a finished turn. A chat deleted in the meantime stays deleted."""
        with closing(self._connect()) as db, db:
            row = db.execute("select chat_id, question from pending where id = ?", (turn_id,)).fetchone()
            if row is None:
                return False
            db.execute("delete from pending where id = ?", (turn_id,))
            self._insert_turn(db, turn_id, row["chat_id"], row["question"], answer)
        return True

    def fail_turn(self, turn_id: str, error: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("update pending set state = ?, error = ? where id = ?", (FAILED, error, turn_id))

    def interrupt_all(self) -> None:
        """At startup: the job queue lives in memory, so anything still working was stopped by the restart."""
        with closing(self._connect()) as db, db:
            db.execute("update pending set state = ? where state = ?", (INTERRUPTED, WORKING))
            for row in db.execute("select id, answer from turns where answer like ?", (f'%"vetting": {{"state": "{WORKING}"%',)).fetchall():
                answer = json.loads(row["answer"]) | {"vetting": {"state": INTERRUPTED}}
                db.execute("update turns set answer = ? where id = ?", (json.dumps(answer), row["id"]))

    def restart_turn(self, chat_id: str) -> dict:
        """Try again: the failed or interrupted question goes back to working."""
        self.get(chat_id)
        with closing(self._connect()) as db, db:
            row = db.execute("select * from pending where chat_id = ? and state != ?", (chat_id, WORKING)).fetchone()
            if row is None:
                raise NotAllowed("There's nothing to try again in this chat.")
            db.execute("update pending set state = ?, error = '', created_at = ? where id = ?", (WORKING, _now(), row["id"]))
        return {"id": row["id"], "question": row["question"], "mode": row["mode"]}

    def retitle(self, chat_id: str, title: str) -> None:
        """Swaps the stand-in name for a better one. An unusable name leaves the chat as it is."""
        if title := tidy_title(title):
            with closing(self._connect()) as db, db:
                db.execute("update chats set title = ? where id = ?", (title, chat_id))

    def set_expansion(self, chat_id: str, turn_id: str, text: str, field: str = "web_expanded") -> dict:
        """Stores the long "whole protocol" reading on its turn, so it is still there when she comes back."""
        self.get(chat_id)
        with closing(self._connect()) as db, db:
            row = db.execute(
                "select answer from turns where id = ? and chat_id = ?", (turn_id, chat_id)
            ).fetchone()
            if row is None:
                raise NotFound("That answer doesn't exist.")
            answer = json.loads(row["answer"]) | {field: text}
            db.execute("update turns set answer = ? where id = ?", (json.dumps(answer), turn_id))
        return self.get(chat_id)

    def set_handout(self, chat_id: str, turn_id: str, text: str) -> dict:
        """Stores the client handout on its turn, so opening it again costs nothing."""
        return self.set_expansion(chat_id, turn_id, text, field="handout")

    def set_vetting(self, turn_id: str, vetting: dict) -> None:
        """Stores the source check on its answer. A chat deleted in the meantime stays deleted."""
        with closing(self._connect()) as db, db:
            row = db.execute("select answer from turns where id = ?", (turn_id,)).fetchone()
            if row is not None:
                answer = json.loads(row["answer"]) | {"vetting": vetting}
                db.execute("update turns set answer = ? where id = ?", (json.dumps(answer), turn_id))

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
            db.execute("delete from pending where chat_id = ?", (chat_id,))
            db.execute("delete from turns where chat_id = ?", (chat_id,))
            db.execute("delete from chats where id = ?", (chat_id,))
