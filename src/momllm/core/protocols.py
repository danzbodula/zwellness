"""The protocol library: readable articles with every claim tied to a source.

New work stays in drafts. Only her yes moves a protocol into the library.
"""

from __future__ import annotations

import html
import json
import re
import secrets
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from momllm.core.errors import NotAllowed, NotFound

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class Citation(BaseModel):
    title: str
    url: str = ""
    page: str = ""
    section: str = ""
    evidence: str = ""
    excerpt: str = ""  # the cited passage, so she can check a point without leaving the article

    @field_validator("title")
    @classmethod
    def _no_brackets(cls, title: str) -> str:
        """PubMed marks translated titles with [brackets], which would break a link, so they're dropped on load."""
        return " ".join(title.replace("[", "").replace("]", "").split())


class Claim(BaseModel):
    text: str
    citations: list[Citation] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)

    @field_validator("citations")
    @classmethod
    def _each_source_once(cls, citations: list[Citation]) -> list[Citation]:
        """The same page cited twice under one point is listed once."""
        unique: dict[tuple[str, str], Citation] = {}
        for c in citations:
            unique.setdefault((c.url, "") if c.url else (c.title, c.page), c)
        return list(unique.values())


class Section(BaseModel):
    heading: str
    claims: list[Claim] = Field(default_factory=list)
    note: str = ""


class Protocol(BaseModel):
    name: str
    title: str
    topic: str
    focus: str = ""
    status: str = "draft"
    version: int = 1
    summary: list[Claim] = Field(default_factory=list)  # "Summary": the protocol in a few lines, each tied to sources
    sections: list[Section] = Field(default_factory=list)
    pending_feedback: str = ""
    pending_section: str = ""
    update_reason: str = ""
    updated_at: str = ""
    searches: list[str] = Field(default_factory=list)
    last_researched: str = ""
    changes: list[str] = Field(default_factory=list)

    def flagged(self) -> int:
        return sum(1 for c in [*self.summary, *(c for s in self.sections for c in s.claims)] if c.flags)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# The kinds of source a protocol rests on, in the order the page shows them.
KINDS = ["yours", "holistic", "research", "contested", "conventional"]
RESEARCH_WORDS = re.compile(r"review|trial|study|research|evidence|government|journal|database|literature|registry")
# A short bold name leading a point, like "**Berberine**: ...", so herbs, markers and cautions line up in a table.
LEAD = re.compile(r"^\*\*(?P<label>[^*]{1,60})\*\*\s*[:—–-]?\s*(?P<rest>.*)$")
PLAIN_LEAD = re.compile(r"^(?P<label>[A-Z][\w'’()/ -]{0,40}?)\s*:\s+(?P<rest>.+)$")
# For showing a dose in the table. Checks use doses.DOSE, the one shared pattern.
DOSE_PHRASE = re.compile(
    r"\b\d+(?:[.,]\d+)?(?:\s?[-–]\s?\d+(?:[.,]\d+)?)?\s?(?:mg|mcg|µg|g|ml|mL|iu|IU|drops?|tsp|tbsp|caps?|capsules?|tablets?)\b"
    r"(?:\s(?:(?:once|twice|two times|three times|[1-3]-[2-4] times)\s)?(?:daily|a day|per day))?",
    re.IGNORECASE,
)


def source_kind(evidence: str) -> str:
    """The same sorting the app's source tags use: hers, holistic, research, contested or conventional."""
    label = evidence.lower()
    if "contested" in label:
        return "contested"
    if "her " in label or "saved page" in label:
        return "yours"
    if "holistic" in label:
        return "holistic"
    if RESEARCH_WORDS.search(label):
        return "research"
    return "conventional"


def split_lead(text: str) -> tuple[str, str]:
    """A point's short name and the rest, when it has one."""
    if match := LEAD.match(text) or PLAIN_LEAD.match(text):
        return match["label"].strip(), match["rest"].strip()
    return "", text


# The labelled parts a point can carry ("... Target: 2–6 µIU/mL. Dose: 500 mg. Watch out: ..."), each its own column.
PART = re.compile(r"(?:^|(?<=[.;,)\s]))\s*(Target|Optimal range|Functional range|Dose|Watch out|Caution)\s*:\s*", re.IGNORECASE)
PART_KEY = {"target": "target", "optimal range": "target", "functional range": "target", "dose": "dose",
            "watch out": "caution", "caution": "caution"}  # fmt: skip
# Older protocols' table sections, with their column names.
LEGACY_COLUMNS = {
    "Herbs and supplements": ["Herb or supplement", "Why and how"],
    "Labs and markers": ["Marker", "What it tells you"],
    "Safety and interactions": ["Watch for", "Caution"],
}


# A "Watch out" earns its column only when it names a way a patient could be hurt: an interaction, a
# contraindication, a population at risk or a dose limit.
HARM = re.compile(
    r"interact|avoid|pregnan|breastfe|nursing|lactat|contraindicat|caution|risk|toxic|overdose|allerg|bleed|"
    r"kidney|renal|liver|hepat|hypoglyc|low(?:er|ers|ering)? (?:blood )?(?:sugar|glucose)|blood pressure|"
    r"thinner|warfarin|anticoag|metformin|insulin|sulfonyl|medication|drug|sedat|seizure|epilep|children|infant|"
    r"elderly|surgery|\bnot (?:for|in|with|during|recommended)|do not|don't|max(?:imum)?|exceed|upper limit|side effect",
    re.IGNORECASE,
)


def split_parts(text: str) -> tuple[str, dict[str, str]]:
    """A point's main text, and its labelled parts: target, dose and caution."""
    pieces = PART.split(text)
    main, parts = pieces[0].strip(), {}
    for label, value in zip(pieces[1::2], pieces[2::2], strict=False):
        key = PART_KEY[label.lower()]
        parts[key] = f"{parts[key]}; {value.strip()}" if key in parts else value.strip()
    trim = lambda s: s.strip().rstrip(".;,").strip()  # noqa: E731
    return trim(main), {k: trim(v) for k, v in parts.items() if trim(v)}


def view(protocol: Protocol, table_sections: set[str], layouts: dict | None = None) -> dict:
    """The article as the app shows it: the Summary at the top, each section in its own layout (a paragraph,
    numbered steps, a list, or a table with Target, Dose and Watch out columns), numbered sources listed once at the
    end, and how many sources of each kind it rests on. Worked out in code, not by the model."""
    layouts = layouts or {}
    numbers: dict[tuple[str, str], int] = {}
    sources: list[dict] = []

    def number(c: Citation) -> int:
        key = (c.url, "") if c.url else (c.title, c.page)
        if key not in numbers:
            numbers[key] = len(sources) + 1
            sources.append(c.model_dump() | {"number": numbers[key], "kind": source_kind(c.evidence)})
        return numbers[key]

    def point(claim: Claim) -> dict:
        label, rest = split_lead(clean_claim(claim.text))
        text, parts = split_parts(rest)
        if parts.get("caution") and not HARM.search(parts["caution"]):  # advice, not a caution: it stays in the text
            text = f"{text}. {parts.pop('caution')}"
        dose = parts.get("dose") or "; ".join(dict.fromkeys(m.group().strip() for m in DOSE_PHRASE.finditer(text)))
        return {"label": label, "text": text, "dose": dose, "target": parts.get("target", ""),
                "caution": parts.get("caution", ""), "sources": [number(c) for c in claim.citations],
                "flags": claim.flags}  # fmt: skip

    glance = [point(c) for c in protocol.summary]
    sections = []
    for section in protocol.sections:
        points = [point(c) for c in section.claims]
        named = sum(1 for p in points if p["label"])
        config = layouts.get(section.heading)
        layout = config.layout if config else ("table" if section.heading in table_sections else "list")
        if layout == "table" and not (points and named / len(points) >= 0.6):
            layout = "list"  # a table needs named rows
        columns = (config.columns if config and config.columns else LEGACY_COLUMNS.get(section.heading, []))
        sections.append({"heading": section.heading, "note": section.note, "layout": layout,
                         "columns": columns, "points": points})  # fmt: skip
    mix = {kind: sum(1 for s in sources if s["kind"] == kind) for kind in KINDS}
    return {"glance": glance, "sections": sections, "sources": sources, "mix": mix}


def _place(citation: Citation) -> str:
    if citation.page:
        return f", p. {citation.page}"
    return ""


def clean_claim(text: str) -> str:
    return re.sub(r"\s*\[\d+(?:\s*,\s*\d+)*\]", "", text).strip()


def render_markdown(p: Protocol) -> str:
    lines = [f"# {p.title}", "", f"Status: {p.status}, version {p.version}"]
    if p.update_reason:
        lines += ["", f"**Needs an update:** {p.update_reason}"]
    parts = [("Summary", "", p.summary)] if p.summary else []
    parts += [(f"{n}. {s.heading}", s.note, s.claims) for n, s in enumerate(p.sections, start=1)]
    for heading, note, claims in parts:
        lines += ["", f"## {heading}", ""]
        if note:
            lines.append(f"*{note}*")
        for claim in claims:
            lines.append(f"- {clean_claim(claim.text)}")
            for citation in claim.citations:
                link = f"[{citation.title}]({citation.url})" if citation.url else citation.title
                lines.append(f"  - Source: {link}{_place(citation)} ({citation.evidence})")
            for flag in claim.flags:
                lines.append(f"  - **Check:** {flag}")
    return "\n".join(lines) + "\n"


STYLE = """
body { font: 18px/1.6 Georgia, serif; max-width: 46rem; margin: 2rem auto; padding: 0 1rem; color: #1c2430; }
h1, h2 { font-family: Segoe UI, sans-serif; line-height: 1.25; } li { margin: .45rem 0; }
.source { font-size: .85em; color: #4a5568; } .check { color: #a33; font-weight: 600; }
"""


def render_html(p: Protocol) -> str:
    """A self-contained page. It loads nothing from outside."""
    parts = [f"<h1>{html.escape(p.title)}</h1><p>Status: {p.status}, version {p.version}</p>"]
    if p.update_reason:
        parts.append(f'<p class="check">Needs an update: {html.escape(p.update_reason)}</p>')
    blocks = [("Summary", "", p.summary)] if p.summary else []
    blocks += [(f"{n}. {s.heading}", s.note, s.claims) for n, s in enumerate(p.sections, start=1)]
    for heading, note, claims in blocks:
        parts.append(f"<h2>{html.escape(heading)}</h2>")
        if note:
            parts.append(f"<p><em>{html.escape(note)}</em></p>")
        parts.append("<ul>")
        for claim in claims:
            sub = []
            for c in claim.citations:
                name = html.escape(c.title)
                link = f'<a href="{html.escape(c.url)}">{name}</a>' if c.url.startswith("http") else name
                sub.append(f'<li class="source">Source: {link}{_place(c)} ({html.escape(c.evidence)})</li>')
            sub += [f'<li class="check">Check: {html.escape(f)}</li>' for f in claim.flags]
            parts.append(f"<li>{html.escape(clean_claim(claim.text))}<ul>{''.join(sub)}</ul></li>")
        parts.append("</ul>")
    body = "".join(parts)
    return (
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{html.escape(p.title)}</title>'
        f"<style>{STYLE}</style><body>{body}</body></html>"
    )


def _load(folder: Path) -> Protocol:
    return Protocol.model_validate_json((folder / "protocol.json").read_text(encoding="utf-8"))


def _write(folder: Path, protocol: Protocol) -> Protocol:
    """Writes the JSON, the article and the HTML. Earlier versions are kept."""
    (folder / "history").mkdir(parents=True, exist_ok=True)
    if (folder / "protocol.json").exists():
        previous = _load(folder)
        if previous.version != protocol.version:
            (folder / "history" / f"v{previous.version}.json").write_text(
                previous.model_dump_json(indent=2), encoding="utf-8"
            )
    protocol.updated_at = datetime.now(UTC).isoformat(timespec="seconds")
    (folder / "protocol.json").write_text(protocol.model_dump_json(indent=2), encoding="utf-8")
    (folder / "protocol.md").write_text(render_markdown(protocol), encoding="utf-8")
    (folder / "protocol.html").write_text(render_html(protocol), encoding="utf-8")
    return protocol


class ProtocolLibrary:
    def __init__(self, root: Path, private_drafts: Path | None = None) -> None:
        self.root = root
        self.drafts_root = root / ".drafts"
        self.drafts_root.mkdir(parents=True, exist_ok=True)
        # Drafts made from a chat. A chat can name a client, so these stay inside the patient lock, under names that
        # say nothing, until she keeps them. Without the folder (some tests), they go with the other drafts.
        self.private_drafts = private_drafts or self.drafts_root
        self.private_drafts.mkdir(parents=True, exist_ok=True)

    def _draft_folder(self, name: str) -> Path:
        """Where a draft is, or would be written: inside the lock if it was made from a chat."""
        private = self.private_drafts / name
        return private if (private / "protocol.json").exists() else self.drafts_root / name

    def is_saved(self, name: str) -> bool:
        return bool(SLUG.match(name)) and (self.root / name / "protocol.json").exists()

    def is_draft(self, name: str) -> bool:
        return bool(SLUG.match(name)) and (self._draft_folder(name) / "protocol.json").exists()

    def folder(self, name: str) -> Path:
        """A draft is the newest copy, so it's found first."""
        if self.is_draft(name):
            return self._draft_folder(name)
        if self.is_saved(name):
            return self.root / name
        raise NotFound("That protocol doesn't exist.")

    def get(self, name: str) -> Protocol:
        return _load(self.folder(name))

    def save_draft(self, protocol: Protocol) -> Protocol:
        return _write(self._draft_folder(protocol.name), protocol)

    def save_private_draft(self, protocol: Protocol) -> Protocol:
        """A new draft made from a chat: kept inside the patient lock, in a folder whose name is a random id. Its
        title is inside the file, where the lock covers it."""
        protocol.name = f"d-{secrets.token_hex(6)}"
        return _write(self.private_drafts / protocol.name, protocol)

    def keep(self, name: str, accept_flags: bool = False) -> Protocol:
        """Her yes. This is the only way into the library."""
        if not self.is_draft(name):
            raise NotFound("There's no draft with that name.")
        draft = self.get(name)
        if draft.pending_feedback:
            raise NotAllowed("This draft has a disagreement waiting. Revise it first.")
        if draft.flagged() and not accept_flags:
            raise NotAllowed(f"{draft.flagged()} claim(s) still need checking.")
        draft.status = "saved"
        draft.update_reason = ""
        kept = _write(self.root / name, draft)
        history = self.root / name / "history"
        for old in (self._draft_folder(name) / "history").glob("v*.json"):
            shutil.copy2(old, history / old.name)
        shutil.rmtree(self._draft_folder(name))
        return kept

    def discard(self, name: str) -> None:
        if not self.is_draft(name):
            raise NotFound("There's no draft with that name.")
        shutil.rmtree(self._draft_folder(name))

    def list(self) -> list[Protocol]:
        return [_load(p) for p in sorted(self.root.iterdir()) if p.is_dir() and self.is_saved(p.name)]

    def drafts(self) -> list[Protocol]:
        folders = {p.name: p for root in (self.drafts_root, self.private_drafts) for p in root.iterdir()}
        return [_load(self._draft_folder(name)) for name in sorted(folders) if self.is_draft(name)]

    def article(self, name: str) -> str:
        """Rendered fresh from the protocol, so a fix to how articles are written reaches older ones too."""
        return render_markdown(self.get(name))

    def versions(self, name: str) -> list[int]:
        files = (self.folder(name) / "history").glob("v*.json")
        return sorted(int(f.stem[1:]) for f in files)

    def mark_needs_update(self, name: str, reason: str) -> None:
        protocol = _load(self.root / name) if self.is_saved(name) else self.get(name)
        protocol.status = "needs update"
        protocol.update_reason = reason
        _write(self.folder(name), protocol)

    def mark_researched(self, name: str, when: str) -> None:
        protocol = _load(self.root / name)
        protocol.last_researched = when
        _write(self.root / name, protocol)

    def due(self, days: int) -> list[Protocol]:
        """Saved protocols whose research is older than the limit."""
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
        return [p for p in self.list() if p.last_researched < cutoff and not self.is_draft(p.name)]

    def search(self, words: str) -> list[Protocol]:
        wanted = set(re.findall(r"\w+", words.lower()))
        return [p for p in self.list() if wanted & set(re.findall(r"\w+", f"{p.title} {p.topic}".lower()))]


def to_tool_text(protocol: Protocol) -> str:
    lines = [f"Protocol: {protocol.title} ({protocol.status})"]
    for section in protocol.sections:
        lines.append(section.heading)
        lines += [f"- {clean_claim(c.text)}" for c in section.claims]
    return "\n".join(lines)


def summary(protocol: Protocol) -> dict:
    data = json.loads(protocol.model_dump_json(exclude={"sections"}))
    data["flagged_claims"] = protocol.flagged()
    return data


def claim_changes(old: Protocol, new: Protocol) -> list[str]:
    """Lists what changed between two versions, for her to read before saving."""
    before = {clean_claim(c.text) for s in old.sections for c in s.claims}
    after = {clean_claim(c.text) for s in new.sections for c in s.claims}
    return [f"New: {c}" for c in sorted(after - before)] + [f"Removed: {c}" for c in sorted(before - after)]
