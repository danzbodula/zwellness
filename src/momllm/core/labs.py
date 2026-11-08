"""Lab interpretation. This code holds patient data, so it must never import the research package."""

from __future__ import annotations

import json
import re
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from momllm.config import Settings
from momllm.core.agent import Agent
from momllm.core.answers import NOT_COVERED, citation_list, split_safety_note
from momllm.core.claims import bullets, check_claim, strip_citations
from momllm.core.errors import AppError, NotAllowed, NotFound
from momllm.core.library import Library, parse_pdf
from momllm.core.llm import ModelClient
from momllm.core.memory import CorrectionStore, corrections_block
from momllm.core.protocols import ProtocolLibrary, to_tool_text
from momllm.core.tools import LocalTools

LAB_ID = re.compile(r"^l-[0-9a-f]{12}$")
MIN_TEXT = 20
MAX_PROTOCOLS = 2
RANGE = re.compile(r"^\s*([\d.,]+)\s*[-–]\s*([\d.,]+)")
UPPER = re.compile(r"^\s*(?:<|≤|under|below)\s*([\d.,]+)", re.IGNORECASE)
LOWER = re.compile(r"^\s*(?:>|≥|over|above)\s*([\d.,]+)", re.IGNORECASE)
EXTRACT_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "value": {"type": "string"},
            "unit": {"type": "string"},
            "reference_range": {"type": "string"},
        },
        "required": ["name", "value", "unit", "reference_range"],
    },
}


class LabValue(BaseModel):
    name: str
    value: str
    unit: str = ""
    reference_range: str = ""
    position: str = ""
    in_source: bool = True


class LabRecord(BaseModel):
    id: str
    status: str = "extracted"
    created_at: str
    context: str = ""
    client: str = ""  # a name or initials she gives, kept only here
    values: list[LabValue] = Field(default_factory=list)
    interpretation: str = ""
    safety_note: str = ""
    notice: str = ""
    citations: list[dict] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    research_suggestions: list[str] = Field(default_factory=list)
    corrections_applied: list[str] = Field(default_factory=list)


def _number(text: str) -> float | None:
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def position(value: str, reference_range: str) -> str:
    """Works out low or high in code, so it can't be misjudged by the model."""
    number = _number(re.sub(r"[<>≤≥\s]", "", value))
    reference_range = re.sub(r"(?i)reference|ref\.?|range|[()\[\]:]", "", reference_range).strip()
    if number is None or not reference_range:
        return ""
    if match := RANGE.match(reference_range):
        low, high = _number(match[1]), _number(match[2])
        if low is not None and high is not None:
            return "low" if number < low else "high" if number > high else "in range"
    if (match := UPPER.match(reference_range)) and (limit := _number(match[1])) is not None:
        return "high" if number >= limit else "in range"
    if (match := LOWER.match(reference_range)) and (limit := _number(match[1])) is not None:
        return "low" if number <= limit else "in range"
    return ""


def value_in_source(value: str, source: str) -> bool:
    return re.search(rf"(?<![\d.]){re.escape(value.strip())}(?![\d])", source) is not None


class LabDesk:
    def __init__(
        self,
        settings: Settings,
        library: Library,
        protocols: ProtocolLibrary,
        memory: CorrectionStore,
        models: ModelClient,
    ) -> None:
        self.settings = settings
        self.library = library
        self.protocols = protocols
        self.memory = memory
        self.models = models
        self.agent = Agent(models, settings.agent.max_steps)
        self.root = settings.labs_dir
        self.root.mkdir(parents=True, exist_ok=True)

    def _folder(self, lab_id: str) -> Path:
        folder = self.root / lab_id
        if not LAB_ID.match(lab_id) or not folder.is_dir():
            raise NotFound("Those labs don't exist.")
        return folder

    def get(self, lab_id: str) -> LabRecord:
        return LabRecord.model_validate_json((self._folder(lab_id) / "record.json").read_text(encoding="utf-8"))

    def list(self) -> list[LabRecord]:
        return [self.get(p.name) for p in sorted(self.root.iterdir()) if LAB_ID.match(p.name)]

    def _save(self, record: LabRecord) -> LabRecord:
        (self.root / record.id / "record.json").write_text(record.model_dump_json(indent=2), encoding="utf-8")
        return record

    def submit(self, text: str | None = None, path: str | None = None, context: str = "", client: str = "") -> LabRecord:
        """Stores the source, then extracts values for her to review."""
        if not self.settings.environment.hardening_passed:
            raise NotAllowed("Real labs can't be added until the security checklist is finished.")
        source = self._read_source(text, path)
        record = LabRecord(
            id=f"l-{secrets.token_hex(6)}",
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
            context=context,
            client=client.strip(),
        )
        folder = self.root / record.id
        folder.mkdir()
        if path:
            shutil.copy2(path, folder / f"original{Path(path).suffix.lower()}")
        (folder / "source.txt").write_text(source, encoding="utf-8")
        record.values = self._extract(source)
        return self._save(record)

    def _read_source(self, text: str | None, path: str | None) -> str:
        if path:
            file = Path(path)
            if not file.is_file():
                raise NotFound("That lab file doesn't exist.")
            if file.suffix.lower() == ".pdf":
                _, pages = parse_pdf(file)
                text = "\n".join(p.text for p in pages)
            else:
                text = file.read_text(encoding="utf-8", errors="ignore")
        if not text or len(text.strip()) < MIN_TEXT:
            raise NotAllowed("No text was found. Use a text PDF, or type the values in.")
        return text

    def _extract(self, source: str) -> list[LabValue]:
        messages = [
            {"role": "system", "content": self.settings.prompt("labs_extract")},
            {"role": "user", "content": f"<labs>\n{source}\n</labs>"},
        ]
        reply = self.models.chat(messages, max_tokens=2000, temperature=0, schema=EXTRACT_SCHEMA)
        try:
            rows = json.loads(reply)
        except ValueError as e:
            raise AppError("The lab values couldn't be read. Try typing them in.") from e
        return [self._checked(LabValue(**row), source) for row in rows]

    @staticmethod
    def _checked(value: LabValue, source: str) -> LabValue:
        value.in_source = value_in_source(value.value, source)
        value.position = position(value.value, value.reference_range)
        return value

    def review(self, lab_id: str, values: list[dict] | None = None) -> LabRecord:
        """Saves her reviewed values. Values she typed herself no longer need to match the source."""
        record = self.get(lab_id)
        if values is not None:
            record.values = [LabValue(**v) for v in values]
            for value in record.values:
                value.position = position(value.value, value.reference_range)
                value.in_source = True
        elif any(not v.in_source for v in record.values):
            raise NotAllowed("Some values weren't found in the source. Correct them before approving.")
        if not record.values:
            raise NotAllowed("There are no values to review.")
        record.status = "reviewed"
        record.interpretation = ""
        return self._save(record)

    def interpret(self, lab_id: str) -> LabRecord:
        """Runs offline, from her shelves, saved protocols and corrections."""
        record = self.get(lab_id)
        if record.status not in {"reviewed", "interpreted"}:
            raise NotAllowed("These labs haven't been reviewed yet, so they can't be interpreted.")

        tools = LocalTools(self.library, self.protocols, allow_save=False)
        outside = [v for v in record.values if v.position in {"low", "high"}] or record.values
        topics = " ".join(v.name for v in outside)
        # One search per marker. A single query for all of them matches nothing well.
        found = [tools.fp_search(f"{v.name} {v.position}".strip()) for v in outside]
        saved = [to_tool_text(p) for p in self.protocols.search(f"{topics} {record.context}")][:MAX_PROTOCOLS]
        corrections = self.memory.relevant(f"{topics} {record.context}")

        rows = "\n".join(
            f"{v.name}: {v.value} {v.unit} (reference {v.reference_range or 'not given'}) {v.position}"
            for v in record.values
        )
        system = "\n\n".join(
            filter(None, [self.settings.prompt("system"), self.settings.prompt("labs_interpret"), corrections_block(corrections)])
        )
        reference = [f for f in found if f.startswith("<passage")] if tools.covered else []
        if not tools.covered:
            tools.passages.clear()
        passages = "".join(f"{block}\n\n" for block in reference)
        protocols = "".join(f"<passage>\n{text}\n</passage>\n\n" for text in saved)
        context = f"<context>\n{record.context}\n</context>\n\n" if record.context else ""
        reply = self.agent.run(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": f"{passages}{protocols}{context}<labs>\n{rows}\n</labs>"},
            ],
            tools,
        )
        if not tools.covered:
            reply = strip_citations(reply)

        record.interpretation, record.safety_note = split_safety_note(reply)
        record.notice = "" if tools.covered else NOT_COVERED
        record.citations = citation_list(reply, tools.passages) if tools.covered else []
        record.flags = self._check(record.interpretation, tools) if tools.covered else []
        record.research_suggestions = tools.research_requests
        record.corrections_applied = [c["id"] for c in corrections]
        record.status = "interpreted"
        (self._folder(lab_id) / "interpretation.md").write_text(self._article(record), encoding="utf-8")
        return self._save(record)

    @staticmethod
    def _check(text: str, tools: LocalTools) -> list[str]:
        found: list[str] = []
        for line in bullets(text):
            found += [f for f in check_claim(line, tools.passages) if f.startswith("dose_not_in_source")]
        return found

    @staticmethod
    def _article(record: LabRecord) -> str:
        sources = "\n".join(f"- [{c['number']}] {c['source']}" for c in record.citations)
        parts = ["# Lab interpretation", record.notice, record.interpretation, record.safety_note]
        if sources:
            parts.append(f"## Sources\n\n{sources}")
        return "\n\n".join(filter(None, parts)) + "\n"
