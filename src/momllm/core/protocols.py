"""The protocol library: readable articles with every claim tied to a source.

New work stays in drafts. Only her yes moves a protocol into the library.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, Field

from momllm.core.errors import NotAllowed, NotFound

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class Citation(BaseModel):
    title: str
    url: str = ""
    page: str = ""
    section: str = ""
    evidence: str = ""


class Claim(BaseModel):
    text: str
    citations: list[Citation] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)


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
    sections: list[Section] = Field(default_factory=list)
    pending_feedback: str = ""
    pending_section: str = ""
    update_reason: str = ""
    updated_at: str = ""
    searches: list[str] = Field(default_factory=list)
    last_researched: str = ""
    changes: list[str] = Field(default_factory=list)

    def flagged(self) -> int:
        return sum(1 for s in self.sections for c in s.claims if c.flags)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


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
    for number, section in enumerate(p.sections, start=1):
        lines += ["", f"## {number}. {section.heading}", ""]
        if section.note:
            lines.append(f"*{section.note}*")
        for claim in section.claims:
            lines.append(f"- {clean_claim(claim.text)}")
            for citation in claim.citations:
                # PubMed marks translated titles with [brackets], which would break the link.
                title = citation.title.replace("[", "").replace("]", "")
                link = f"[{title}]({citation.url})" if citation.url else title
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
    for number, section in enumerate(p.sections, start=1):
        parts.append(f"<h2>{number}. {html.escape(section.heading)}</h2>")
        if section.note:
            parts.append(f"<p><em>{html.escape(section.note)}</em></p>")
        parts.append("<ul>")
        for claim in section.claims:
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
    def __init__(self, root: Path) -> None:
        self.root = root
        self.drafts_root = root / ".drafts"
        self.drafts_root.mkdir(parents=True, exist_ok=True)

    def is_saved(self, name: str) -> bool:
        return bool(SLUG.match(name)) and (self.root / name / "protocol.json").exists()

    def is_draft(self, name: str) -> bool:
        return bool(SLUG.match(name)) and (self.drafts_root / name / "protocol.json").exists()

    def folder(self, name: str) -> Path:
        """A draft is the newest copy, so it's found first."""
        if self.is_draft(name):
            return self.drafts_root / name
        if self.is_saved(name):
            return self.root / name
        raise NotFound("That protocol doesn't exist.")

    def get(self, name: str) -> Protocol:
        return _load(self.folder(name))

    def save_draft(self, protocol: Protocol) -> Protocol:
        return _write(self.drafts_root / protocol.name, protocol)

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
        for old in (self.drafts_root / name / "history").glob("v*.json"):
            shutil.copy2(old, history / old.name)
        shutil.rmtree(self.drafts_root / name)
        return kept

    def discard(self, name: str) -> None:
        if not self.is_draft(name):
            raise NotFound("There's no draft with that name.")
        shutil.rmtree(self.drafts_root / name)

    def list(self) -> list[Protocol]:
        return [_load(p) for p in sorted(self.root.iterdir()) if p.is_dir() and self.is_saved(p.name)]

    def drafts(self) -> list[Protocol]:
        return [_load(p) for p in sorted(self.drafts_root.iterdir()) if self.is_draft(p.name)]

    def article(self, name: str) -> str:
        return (self.folder(name) / "protocol.md").read_text(encoding="utf-8")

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
