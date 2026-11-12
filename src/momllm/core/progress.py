"""The steps an answer has gone through so far, for the chat to show while she waits.

Each step is a fixed, plain sentence with at most a count in it ("Reading 5 passages from your library"). A step never
holds her question, a passage or anything from a note or lab, so it is safe to keep in memory and send to the page.
Steps are reported by the code doing the work at the moment it starts each one; none is shown on a timer.
No network code, no model calls.
"""

import threading
from datetime import UTC, datetime

MAX_STEPS = 40  # a runaway loop can't grow a list without end


class StepLog:
    def __init__(self) -> None:
        self._steps: dict[str, list[dict]] = {}
        self._lock = threading.Lock()

    def add(self, turn_id: str, text: str) -> None:
        """Records that this question's answer has reached a new step. The same step twice in a row is kept once."""
        with self._lock:
            steps = self._steps.setdefault(turn_id, [])
            if steps and steps[-1]["text"] == text:
                return
            if len(steps) < MAX_STEPS:
                steps.append({"text": text, "at": datetime.now(UTC).isoformat(timespec="seconds")})

    def get(self, turn_id: str) -> list[dict]:
        with self._lock:
            return [dict(step) for step in self._steps.get(turn_id, [])]

    def clear(self, turn_id: str) -> None:
        with self._lock:
            self._steps.pop(turn_id, None)
