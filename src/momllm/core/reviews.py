"""Answer reviews: the app's answers beside Claude's reference answers, scored by a critic, for her to grade.

A run is written by the developer's similarity check (Claude Code, on practice data only) and read here. Her grades,
Good or Bad with an optional note, are kept in the same file so the next round of prompt changes can use them.
No network code here.
"""

import json
import re
import threading
from datetime import UTC, datetime
from pathlib import Path

from momllm.core.errors import AppError, NotFound

RUN_ID = re.compile(r"^rv-[0-9a-z-]{4,40}$")
GRADES = {"good", "bad", ""}
SCORES = ("claude_likeness", "scannability", "substance", "constitution")


class ReviewStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, run_id: str) -> Path:
        if not RUN_ID.match(run_id):
            raise NotFound("That review doesn't exist.")
        path = self.folder / f"{run_id}.json"
        if not path.exists():
            raise NotFound("That review doesn't exist.")
        return path

    def list(self) -> list[dict]:
        """Newest first, with how many answers she has graded."""
        runs = []
        for path in sorted(self.folder.glob("rv-*.json"), reverse=True):
            run = json.loads(path.read_text(encoding="utf-8"))
            grades = run.get("grades", {})
            runs.append({
                "id": run["id"], "label": run.get("label", ""), "created_at": run.get("created_at", ""),
                "items": len(run["items"]), "graded": sum(1 for g in grades.values() if g.get("grade")),
                "averages": averages(run["items"]),
            })  # fmt: skip
        return runs

    def get(self, run_id: str) -> dict:
        run = json.loads(self._path(run_id).read_text(encoding="utf-8"))
        return run | {"averages": averages(run["items"])}

    def grade(self, run_id: str, item_id: str, grade: str, note: str = "") -> dict:
        if grade not in GRADES:
            raise AppError("A grade is Good, Bad, or cleared.")
        with self._lock:
            path = self._path(run_id)
            run = json.loads(path.read_text(encoding="utf-8"))
            if item_id not in {i["id"] for i in run["items"]}:
                raise NotFound("That answer isn't in this review.")
            run.setdefault("grades", {})[item_id] = {
                "grade": grade, "note": note.strip()[:2000], "at": datetime.now(UTC).isoformat(timespec="seconds"),
            }  # fmt: skip
            path.write_text(json.dumps(run, indent=1, ensure_ascii=False), encoding="utf-8")
        return run["grades"][item_id]


def averages(items: list[dict]) -> dict:
    out = {}
    for key in SCORES:
        values = [i["scores"][key] for i in items if isinstance(i.get("scores", {}).get(key), (int, float))]
        if values:
            out[key] = round(sum(values) / len(values), 1)
    return out
