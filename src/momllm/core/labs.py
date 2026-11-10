"""Lab interpretation. This code holds patient data, so it must never import the research package."""

from __future__ import annotations

import json
import re
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from momllm.config import FunctionalRange, Settings
from momllm.core.agent import Agent
from momllm.core.answers import NOT_COVERED, SAFETY_HEADING, citation_list, split_safety_note
from momllm.core.claims import strip_citations, tidy_general_labels
from momllm.core.doses import check_doses, read_number
from momllm.core.errors import AppError, NotAllowed, NotFound
from momllm.core.library import Library, parse_pdf
from momllm.core.llm import ModelClient
from momllm.core.memory import CorrectionStore, corrections_block, corrections_shown
from momllm.core.protocols import ProtocolLibrary, to_tool_text
from momllm.core.tools import LocalTools
from momllm.core.uploads import MB, stage_private

LAB_ID = re.compile(r"^l-[0-9a-f]{12}$")
LAB_FILE_TYPES = [".pdf", ".txt"]
LAB_UPLOAD_LIMIT = 20 * MB
SAFETY_ONLY = (
    'Write only the section headed "Safety and evidence" for this reading: herb-drug interactions, contraindications '
    "such as pregnancy, and where modern research agrees or differs. A few sentences. Nothing else."
)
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
    misplaced: bool = False  # the number is in the report, but not beside this marker
    functional_range: str = ""  # her optimal range for this marker, from config\functional_ranges.toml
    functional: str = ""  # "below optimal", "optimal" or "above optimal", worked out in code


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
    unread_lines: list[str] = Field(default_factory=list)  # report lines with a number that no value was read from
    research_suggestions: list[str] = Field(default_factory=list)
    corrections_applied: list[str] = Field(default_factory=list)
    corrections: list[dict] = Field(default_factory=list)  # the same corrections in her words, shown by the reading


def _number(text: str) -> float | None:
    """ "1,200" is twelve hundred; "4,5" is four and a half, as a European report writes it."""
    try:
        return read_number(text)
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


NUMBER_ON_LINE = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?(?![\w])")
A_DATE = re.compile(r"\b\d{1,4}[/-]\d{1,2}(?:[/-]\d{1,4})?\b")
# Lines of a report that carry numbers but no result: dates, page numbers, contact details, identifiers.
NOT_A_RESULT = re.compile(
    r"\b(?:page|phone|fax|tel|dob|born|date|collected|received|reported|printed|account|accession|mrn|npi|id|suite|"
    r"street|avenue|ave|road|rd|zip)\b",
    re.IGNORECASE,
)
UNREAD_LIMIT = 20
UNCITED_READING = "This reading cites none of your sources, so treat it as general knowledge and check it."


def _other_names(name: str, ranges: list[FunctionalRange]) -> list[str]:
    """The other names her marker list gives this marker: "HbA1c" for "Hemoglobin A1c"."""
    words = set(_name_words(name))
    for marker in ranges:
        names = [marker.name, *marker.aliases]
        if any(set(_name_words(n)) == words for n in names):
            return names
    return []


def beside_its_marker(value: LabValue, source: str, ranges: list[FunctionalRange] | None = None) -> bool:
    """Whether the number sits on its own marker's line, or on the line under it when the marker's line holds no
    number. Without this, two values swapped between markers both pass as "in the report". A report may name the
    marker in other words, so the names in her marker list count too. When the report names it in none of them
    there is no line to judge by, so the value passes."""
    names = [set(_name_words(n)) for n in [value.name, *_other_names(value.name, ranges or [])]]
    lines = source.splitlines()
    named = [i for i, line in enumerate(lines) if any(n and n <= set(_name_words(line)) for n in names)]
    if not named:
        return True
    for i in named:
        own = lines[i]
        if not NUMBER_ON_LINE.search(own) and i + 1 < len(lines):  # a report that puts the value on the next line
            own = f"{own}\n{lines[i + 1]}"
        if value_in_source(value.value, own):
            return True
    return False


def unread_lines(source: str, values: list[LabValue]) -> list[str]:
    """Lines of the report that hold a number but none of the values read. She sees them, so a result the model
    skipped doesn't go unnoticed. Dates, page numbers and contact lines are left out."""
    found: list[str] = []
    for line in source.splitlines():
        line = line.strip()
        if not re.search(r"[A-Za-z]{2,}", line) or NOT_A_RESULT.search(line):
            continue
        if not NUMBER_ON_LINE.search(A_DATE.sub(" ", line)):
            continue
        if any(v.value.strip() and value_in_source(v.value, line) for v in values):
            continue
        found.append(line[:160])
    return found[:UNREAD_LIMIT]


# Words that make a marker a different test, such as "TSH receptor antibody" or "glucose, urine".
OTHER_TEST = {"urine", "urinary", "antibody", "antibodies", "receptor", "ratio", "index"}
NAME_SLACK = 2  # extra words a report's name may have beyond an alias, like "Vitamin D, 25-OH" for "vitamin d"


def _name_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _unit(text: str) -> str:
    return re.sub(r"\s+", "", text.lower()).replace("µ", "u").replace("μ", "u").replace("mcg", "ug")


def functional_range_for(value: LabValue, ranges: list[FunctionalRange]) -> FunctionalRange | None:
    """Her range for this marker, only when the name and the unit both match."""
    words = _name_words(value.name)
    if not words or OTHER_TEST & set(words):
        return None
    for marker in ranges:
        if _unit(value.unit) not in {_unit(u) for u in marker.units}:
            continue
        for alias in marker.aliases:
            wanted = _name_words(alias)
            if wanted and set(wanted) <= set(words) and len(words) - len(wanted) <= NAME_SLACK:
                return marker
    return None


def functional_reading(value: LabValue, ranges: list[FunctionalRange]) -> tuple[str, str]:
    """Where a value sits in her functional range, worked out in code. Empty when no range applies."""
    marker = functional_range_for(value, ranges)
    number = _number(re.sub(r"[<>≤≥\s]", "", value.value))
    if marker is None or number is None:
        return "", ""
    shown = f"{marker.low:g}-{marker.high:g}"
    if number < marker.low:
        return shown, "below optimal"
    if number > marker.high:
        return shown, "above optimal"
    return shown, "optimal"


def is_panel_value(dose: str, values: list[LabValue]) -> bool:
    """The dose check reads "104 mg" in "Fasting glucose: 104 mg/dL" as a dose. A number and unit that are one of
    the panel's own values aren't a dose, so they're not flagged. Doses of what to take are still checked."""
    match = re.match(r"\s*([\d.,]+)\s?(\S+)", dose)
    if not match:
        return False
    number, unit = _number(match[1]), _unit(match[2])
    return any(_number(v.value.strip()) == number and _unit(v.unit).startswith(unit) for v in values)


def _direction(value: LabValue) -> str:
    """Low or high, from the lab's range first, then her functional range."""
    if value.position in {"low", "high"}:
        return value.position
    return {"below optimal": "low", "above optimal": "high"}.get(value.functional, "")


def _row(value: LabValue) -> str:
    """One value as the model reads it: both ranges, and both readings worked out in code."""
    reading = value.position or "no reference range to compare"
    functional = f"; functional range {value.functional_range}: {value.functional}" if value.functional_range else ""
    return (
        f"{value.name}: {value.value} {value.unit} (reference {value.reference_range or 'not given'}: {reading}"
        f"{functional})"
    )


GENERAL_LABEL = re.compile(r"^(\s*[-*]\s+)(\*\*)?General knowledge:(\*\*)?\s*", re.IGNORECASE)


def drop_contradicting_labels(text: str) -> str:
    """A suggestion can't be both general knowledge and cited. When it has a passage number, the citation stands,
    and its doses are checked against that passage."""
    lines = []
    for line in text.splitlines():
        if GENERAL_LABEL.match(line) and re.search(r"\[\d", line):
            line = GENERAL_LABEL.sub(r"\1", line)
        lines.append(line)
    return "\n".join(lines)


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
        """Her functional ranges are applied on every read, so a change to them shows on older labs too."""
        record = LabRecord.model_validate_json((self._folder(lab_id) / "record.json").read_text(encoding="utf-8"))
        ranges = self.settings.functional_ranges()
        for value in record.values:
            value.functional_range, value.functional = functional_reading(value, ranges)
        return record

    def list(self) -> list[LabRecord]:
        """Labs still being read have a folder but no record yet, and are left out until they do."""
        return [
            self.get(p.name)
            for p in sorted(self.root.iterdir())
            if LAB_ID.match(p.name) and (p / "record.json").exists()
        ]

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
        record.unread_lines = unread_lines(source, record.values)
        return self._save(record)

    def submit_upload(self, filename: str, data: str, context: str = "", client: str = "") -> LabRecord:
        """A lab report sent from the browser. It's staged inside the patient lock under a random name, copied into
        its lab folder as the original, and the staged copy removed."""
        if not self.settings.environment.hardening_passed:
            raise NotAllowed("Real labs can't be added until the security checklist is finished.")
        staged = stage_private(self.root / ".uploads", filename, data, LAB_FILE_TYPES, LAB_UPLOAD_LIMIT)
        try:
            return self.submit(path=str(staged), context=context, client=client)
        finally:
            staged.unlink(missing_ok=True)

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

    def _checked(self, value: LabValue, source: str) -> LabValue:
        found = value_in_source(value.value, source)
        value.misplaced = found and not beside_its_marker(value, source, self.settings.functional_ranges())
        value.in_source = found and not value.misplaced
        value.position = position(value.value, value.reference_range)
        value.functional_range, value.functional = functional_reading(value, self.settings.functional_ranges())
        return value

    def review(self, lab_id: str, values: list[dict] | None = None) -> LabRecord:
        """Saves her reviewed values. Values she typed herself no longer need to match the source."""
        record = self.get(lab_id)
        if values is not None:
            record.values = [LabValue(**v) for v in values]
            ranges = self.settings.functional_ranges()
            for value in record.values:
                value.position = position(value.value, value.reference_range)
                value.functional_range, value.functional = functional_reading(value, ranges)
                value.in_source, value.misplaced = True, False
            source = self._folder(lab_id) / "source.txt"
            record.unread_lines = unread_lines(source.read_text(encoding="utf-8"), record.values) if source.exists() else []
        elif any(not v.in_source for v in record.values):
            raise NotAllowed("Some values weren't found beside their marker in the source. Correct them before approving.")
        if not record.values:
            raise NotAllowed("There are no values to review.")
        record.status = "reviewed"
        record.interpretation = ""
        return self._save(record)

    def interpret(self, lab_id: str, client_notes: str = "") -> LabRecord:
        """Runs offline, from her shelves, saved protocols and corrections."""
        record = self.get(lab_id)
        if record.status not in {"reviewed", "interpreted"}:
            raise NotAllowed("These labs haven't been reviewed yet, so they can't be interpreted.")

        tools = LocalTools(self.library, self.protocols, allow_save=False)
        # Values outside the lab's range or outside her functional range get their own search.
        outside = [v for v in record.values if _direction(v)] or record.values
        topics = " ".join(v.name for v in outside)
        # One search per marker. A single query for all of them matches nothing well.
        found = [tools.fp_search(f"{v.name} {_direction(v)}".strip()) for v in outside]
        saved = [to_tool_text(p) for p in self.protocols.search(f"{topics} {record.context}")][:MAX_PROTOCOLS]
        corrections = self.memory.relevant(f"{topics} {record.context}")

        rows = "\n".join(_row(v) for v in record.values)
        system = "\n\n".join(
            filter(None, [self.settings.prompt("system"), self.settings.prompt("labs_interpret"), corrections_block(corrections)])
        )
        reference = [f for f in found if f.startswith("<passage")] if tools.covered else []
        if not tools.covered:
            tools.passages.clear()
        passages = "".join(f"{block}\n\n" for block in reference)
        protocols = "".join(f"<passage>\n{text}\n</passage>\n\n" for text in saved)
        context = f"<context>\n{record.context}\n</context>\n\n" if record.context else ""
        # Her reviewed notes for this client, so herbs are checked against the medicines and conditions in them.
        context += f"<notes>\n{client_notes}\n</notes>\n\n" if client_notes else ""
        reply = self.agent.run(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": f"{passages}{protocols}{context}<labs>\n{rows}\n</labs>"},
            ],
            tools,
        )
        if not tools.covered:
            reply = strip_citations(reply)
        reply = drop_contradicting_labels(tidy_general_labels(reply))

        record.interpretation, record.safety_note = split_safety_note(reply)
        if not record.safety_note and record.interpretation:
            record.safety_note = self._safety_note(system, rows, record.interpretation)
        record.notice = "" if tools.covered else NOT_COVERED
        record.citations = citation_list(reply, tools.passages) if tools.covered else []
        if not record.citations and not record.notice:  # sources were found, and the reading points at none of them
            record.notice = UNCITED_READING
        # Every dose is checked, cited or not, covered or not: one from general knowledge is marked for her too.
        given = "\n".join([rows, record.context, client_notes, *(c["correct"] for c in corrections)])
        record.flags = self._check(f"{record.interpretation}\n{record.safety_note}", tools, record.values, given)
        record.research_suggestions = tools.research_requests
        record.corrections_applied = [c["id"] for c in corrections]
        record.corrections = corrections_shown(corrections)
        record.status = "interpreted"
        (self._folder(lab_id) / "interpretation.md").write_text(self._article(record), encoding="utf-8")
        return self._save(record)

    def _safety_note(self, system: str, rows: str, interpretation: str) -> str:
        """A long reading can end before its safety note. A reading never goes out without one, so it's asked for
        on its own, from the labs and the reading."""
        reply = self.models.chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": f"<labs>\n{rows}\n</labs>\n\n<reading>\n{interpretation}\n</reading>\n\n{SAFETY_ONLY}"},
            ],
            max_tokens=500,
            temperature=0.2,
        )
        _, note = split_safety_note(f"Safety and evidence\n{reply}" if not SAFETY_HEADING.search(reply) else reply)
        return strip_citations(note)

    @staticmethod
    def _check(text: str, tools: LocalTools, values: list[LabValue], given: str = "") -> list[str]:
        """Doses for her to check: one with no source cited, or one its cited passage doesn't hold. The panel's own
        numbers, and amounts already in her labs, context or notes, aren't doses the reading made up."""
        sources = {number: passage.text for number, passage in enumerate(tools.passages, start=1)}
        kind = {"uncited": "dose_uncited", "not_in_source": "dose_not_in_source"}
        return [
            f"{kind[p['problem']]}: {p['dose']}"
            for p in check_doses(text, sources, given=given)
            if not is_panel_value(p["dose"], values)
        ]

    @staticmethod
    def _article(record: LabRecord) -> str:
        sources = "\n".join(f"- [{c['number']}] {c['source']}" for c in record.citations)
        parts = ["# Lab interpretation", record.notice, record.interpretation, record.safety_note]
        if sources:
            parts.append(f"## Sources\n\n{sources}")
        return "\n\n".join(filter(None, parts)) + "\n"
