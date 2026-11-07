"""A single worker owns the GPU, so OCR and chat never compete for VRAM."""

import itertools
import logging
import queue
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from momllm.core.errors import AppError, NotFound

log = logging.getLogger("momllm")

KEEP_FINISHED = 200


class Priority(IntEnum):
    QUESTION = 0  # a question waits for the current page, not the whole batch
    BATCH = 1


@dataclass
class Job:
    id: str
    kind: str
    state: str = "queued"
    error: str | None = None
    result: Any = None
    done: threading.Event = field(default_factory=threading.Event)

    def public(self) -> dict:
        return {"id": self.id, "kind": self.kind, "state": self.state, "error": self.error}


class JobQueue:
    def __init__(self) -> None:
        self._queue: queue.PriorityQueue = queue.PriorityQueue()
        self._order = itertools.count()
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._worker = threading.Thread(target=self._run, name="gpu-worker", daemon=True)
        self._worker.start()

    def submit(self, kind: str, task: Callable[[], Any], priority: Priority = Priority.BATCH) -> Job:
        job = Job(id=f"j-{secrets.token_hex(6)}", kind=kind)
        with self._lock:
            self._jobs[job.id] = job
            self._prune()
        self._queue.put((priority, next(self._order), job, task))
        return job

    def get(self, job_id: str) -> Job:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise NotFound("That job doesn't exist.")
        return job

    def run(self, kind: str, task: Callable[[], Any], priority: Priority) -> Any:
        """Runs a task on the worker and waits for its result."""
        job = self.submit(kind, task, priority)
        job.done.wait()
        if job.state == "failed":
            raise AppError(job.error or "That didn't work.")
        return job.result

    def pending(self) -> int:
        return self._queue.qsize()

    def wait_until_idle(self) -> None:
        while True:
            with self._lock:
                running = [j for j in self._jobs.values() if not j.done.is_set()]
            if not running:
                return
            running[0].done.wait()

    def _prune(self) -> None:
        finished = [j.id for j in self._jobs.values() if j.done.is_set()]
        for job_id in finished[: max(0, len(finished) - KEEP_FINISHED)]:
            del self._jobs[job_id]

    def _run(self) -> None:
        while True:
            _, _, job, task = self._queue.get()
            job.state = "running"
            try:
                job.result = task()
                job.state = "done"
            except AppError as e:
                job.state, job.error = "failed", e.message
            except Exception as e:  # exception text can carry note content, so only its type is kept
                log.error("Job %s failed: %s", job.kind, type(e).__name__)
                job.state, job.error = "failed", "Something went wrong. The log has the details."
            finally:
                job.done.set()
