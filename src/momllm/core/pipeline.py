"""The notes pipeline: scan, transcribe, review, categorize, summarize."""

import logging
import os
import time
from pathlib import Path

from momllm.config import Settings
from momllm.core import flags as flagging
from momllm.core.errors import AppError, NotAllowed
from momllm.core.jobs import JobQueue
from momllm.core.llm import ModelClient, Reading
from momllm.core.notes import REVIEWED_STATES, Flag, Note, NoteStore, Status, require_reviewed

log = logging.getLogger("momllm")

READERS = ("first_reader", "second_reader")


def _dedupe(flags: list[Flag]) -> list[Flag]:
    seen: set[tuple[str, str]] = set()
    unique = []
    for flag in flags:
        key = (flag.word.lower(), flag.reason)
        if key not in seen:
            seen.add(key)
            unique.append(flag)
    return unique


def wrap_note(text: str) -> str:
    return f"<note>\n{text}\n</note>"


class Pipeline:
    def __init__(self, settings: Settings, store: NoteStore, models: ModelClient, jobs: JobQueue) -> None:
        self.settings = settings
        self.store = store
        self.models = models
        self.jobs = jobs
        self.word_list = flagging.load_word_list(settings.pipeline.word_list)
        self._queued: set[str] = set()

    def scan_inbox(self) -> dict:
        """Takes finished scans from the inbox and queues both readers for each."""
        if not self.settings.environment.hardening_passed:
            raise NotAllowed("Real notes can't be added until the security checklist is finished.")

        inbox = self.settings.inbox
        inbox.mkdir(parents=True, exist_ok=True)
        allowed = self.settings.pipeline.image_extensions
        skipped = 0
        for path in sorted(p for p in inbox.iterdir() if p.is_file()):
            if path.suffix.lower() not in allowed:
                skipped += 1
            elif self._is_finished(path):
                self.store.create(path)

        waiting = [n.id for n in self.store.list(Status.NEW) if n.id not in self._queued]
        self._queued.update(waiting)
        # All first readings run before any second reading, so each model loads once per batch.
        job_ids = [
            self.jobs.submit("read", lambda n=note_id, r=reader: self._read(n, r)).id
            for reader in READERS
            for note_id in waiting
        ]
        return {"accepted": len(waiting), "skipped": skipped, "jobs": job_ids}

    def _is_finished(self, path: Path) -> bool:
        info = path.stat()
        return info.st_size > 0 and time.time() - info.st_mtime >= self.settings.pipeline.stable_seconds

    def _read(self, note_id: str, reader: str) -> None:
        note = self.store.get(note_id)
        if note.status != Status.NEW:
            return
        try:
            reading = self.models.read_image(reader, self.store.image_path(note))
            self.store.save_reading(note_id, reader, {"text": reading.text, "tokens": reading.tokens})
            readings = self.store.readings(note_id)
            if all(r in readings for r in READERS):
                self._finish_transcription(note, readings)
        except AppError:
            self._fail(note, "A model couldn't read this page.")
            raise
        except Exception:
            self._fail(note, "This page couldn't be processed.")
            raise

    def _fail(self, note: Note, reason: str) -> None:
        note.status = Status.FAILED
        note.failure = reason
        self.store.save(note)
        self._queued.discard(note.id)

    def _finish_transcription(self, note: Note, readings: dict) -> None:
        first, second = (
            Reading(readings[r]["text"], [tuple(t) for t in readings[r]["tokens"]]) for r in READERS
        )
        draft, found = flagging.merge_readings(first.text, second.text)
        threshold = self.settings.pipeline.low_probability
        found += flagging.low_probability_words(first.tokens, threshold)
        found += flagging.low_probability_words(second.tokens, threshold)
        found += flagging.near_matches(draft, self.word_list)
        found += flagging.doses(draft)

        self.store.write_transcription(note.id, draft)
        note.flags = _dedupe(found)
        note.status = Status.TRANSCRIBED
        self.store.save(note)
        self._queued.discard(note.id)
        log.info("Note %s transcribed with %d flags", note.id, len(note.flags))

    def open_review(self, note_id: str) -> None:
        """Phase 1 review: the scan and the transcription open in their default apps."""
        note = self.store.get(note_id)
        if note.status != Status.TRANSCRIBED and note.status not in REVIEWED_STATES:
            raise NotAllowed("This note isn't ready for review yet.")
        os.startfile(self.store.image_path(note))
        os.startfile(self.store.transcription_path(note_id))

    def approve(self, note_id: str, text: str | None = None, client: str | None = None) -> Note:
        """Saves her reviewed text. Changing a reviewed note clears what was built from it."""
        note = self.store.get(note_id)
        if note.status != Status.TRANSCRIBED and note.status not in REVIEWED_STATES:
            raise NotAllowed("This note isn't ready for review yet.")
        text = self.store.read_transcription(note_id) if text is None else text
        if not text.strip():
            raise NotAllowed("A reviewed transcription can't be empty.")
        self.store.write_transcription(note_id, text)
        if client is not None:
            note.client = client.strip()
        note.status = Status.REVIEWED
        note.category = None
        note.summary = None
        self.store.save(note)
        return note

    def require_reviewed(self, note_id: str) -> None:
        require_reviewed(self.store.get(note_id))

    def categorize(self, note_id: str) -> Note:
        note = self.store.get(note_id)
        require_reviewed(note)
        categories = self.settings.categories()
        note_text = wrap_note(self.store.read_transcription(note_id))
        messages = [
            {"role": "system", "content": self.settings.prompt("categorize")},
            {"role": "user", "content": f"{note_text}\n\nReply with exactly one of: {', '.join(categories)}"},
        ]
        # Plain text, checked here. Gemma returned nothing when constrained to JSON.
        reply = self.models.chat(messages, max_tokens=20, temperature=0).strip().strip('."*').lower()
        matches = [c for c in categories if c.lower() == reply]
        if not matches:
            raise AppError("The model didn't choose one of her categories.")
        category = matches[0]
        note.category = category
        note.status = Status.CATEGORIZED
        self.store.save(note)
        return note

    def summarize(self, note_id: str) -> Note:
        note = self.store.get(note_id)
        require_reviewed(note)
        if note.category is None:
            note = self.categorize(note_id)

        text = self.store.read_transcription(note_id)
        messages = [
            {"role": "system", "content": self.settings.prompt("summarize")},
            {"role": "user", "content": wrap_note(text)},
        ]
        summary = self.models.chat(messages, max_tokens=500, temperature=0.2).strip()
        unclear = text.count("[unclear")
        if unclear:  # added here so it can't depend on the model
            summary += f"\n\nThe reviewed note still contains {unclear} unclear item(s)."

        note.summary = summary
        note.status = Status.SUMMARIZED
        self.store.save(note)
        self.store.write_summary(note_id, f"# Summary\n\nCategory: {note.category}\n\n{summary}\n")
        return note
