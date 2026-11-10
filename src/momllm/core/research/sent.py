"""The outbound log: one line for everything that left this PC. Search words, page addresses, and when.

Every sender writes here before it sends, so the log can't be shorter than what went out. She reads it in the app.
It holds what was sent and never what came back.
"""

import json
from datetime import UTC, datetime
from pathlib import Path


def record_sent(path: Path, **entry: object) -> None:
    """Adds one line. `entry` holds `query` or `url`, and whatever says how it was sent."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"at": datetime.now(UTC).isoformat(timespec="seconds")} | entry, ensure_ascii=False)
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def read_sent(path: Path, limit: int = 200) -> list[dict]:
    """The latest lines, newest first. A line that can't be read is left out, not guessed at."""
    if not path.exists():
        return []
    entries: list[dict] = []
    for line in reversed(path.read_text(encoding="utf-8").splitlines()):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
        if len(entries) >= limit:
            break
    return entries
