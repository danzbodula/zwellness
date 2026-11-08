"""Note records on disk: one folder per note, named with an opaque ID."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field

from momllm.core.errors import NotAllowed, NotFound

NOTE_ID = re.compile(r"^n-[0-9a-f]{12}$")
TRANSCRIPTION = "transcription.md"
SUMMARY = "summary.md"
RECORD = "record.json"
READERS = "readers.json"


class Status(StrEnum):
    NEW = "new"
    TRANSCRIBED = "transcribed"
    REVIEWED = "reviewed"
    CATEGORIZED = "categorized"
    SUMMARIZED = "summarized"
    FAILED = "failed"


REVIEWED_STATES = {Status.REVIEWED, Status.CATEGORIZED, Status.SUMMARIZED}


class Flag(BaseModel):
    word: str
    reason: str
    detail: str = ""


class Note(BaseModel):
    id: str
    status: Status = Status.NEW
    image: str
    created_at: str
    updated_at: str
    category: str | None = None
    client: str = ""  # a name or initials she gives, kept only here
    flags: list[Flag] = Field(default_factory=list)
    summary: str | None = None
    failure: str | None = None


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _write_atomic(path: Path, text: str) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


class NoteStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def folder(self, note_id: str) -> Path:
        if not NOTE_ID.match(note_id):
            raise NotFound("That note doesn't exist.")
        folder = self.root / note_id
        if not folder.is_dir():
            raise NotFound("That note doesn't exist.")
        return folder

    def create(self, source: Path) -> Note:
        """Moves a scan out of the inbox. The original file name is dropped, as it may name a patient."""
        note_id = f"n-{secrets.token_hex(6)}"
        folder = self.root / note_id
        folder.mkdir()
        image = f"original{source.suffix.lower()}"
        shutil.move(source, folder / image)
        now = _now()
        note = Note(id=note_id, image=image, created_at=now, updated_at=now)
        self.save(note)
        return note

    def get(self, note_id: str) -> Note:
        return Note.model_validate_json((self.folder(note_id) / RECORD).read_text(encoding="utf-8"))

    def save(self, note: Note) -> None:
        note.updated_at = _now()
        _write_atomic(self.root / note.id / RECORD, note.model_dump_json(indent=2))

    def list(self, status: Status | None = None, category: str | None = None) -> list[Note]:
        notes = [
            self.get(p.name) for p in sorted(self.root.iterdir()) if NOTE_ID.match(p.name) and p.is_dir()
        ]
        return [
            n
            for n in notes
            if (status is None or n.status == status) and (category is None or n.category == category)
        ]

    def image_path(self, note: Note) -> Path:
        return self.folder(note.id) / note.image

    def transcription_path(self, note_id: str) -> Path:
        return self.folder(note_id) / TRANSCRIPTION

    def read_transcription(self, note_id: str) -> str:
        path = self.transcription_path(note_id)
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def write_transcription(self, note_id: str, text: str) -> None:
        _write_atomic(self.folder(note_id) / TRANSCRIPTION, text)

    def write_summary(self, note_id: str, text: str) -> None:
        _write_atomic(self.folder(note_id) / SUMMARY, text)

    def save_reading(self, note_id: str, reader: str, reading: dict) -> None:
        path = self.folder(note_id) / READERS
        readings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        readings[reader] = reading
        _write_atomic(path, json.dumps(readings, indent=2))

    def readings(self, note_id: str) -> dict:
        path = self.folder(note_id) / READERS
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def require_reviewed(note: Note) -> None:
    """The review gate. Every step after transcription goes through this check."""
    if note.status not in REVIEWED_STATES:
        raise NotAllowed("This note hasn't been reviewed yet, so it can't be categorized or summarized.")
