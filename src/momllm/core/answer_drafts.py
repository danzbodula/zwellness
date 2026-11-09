"""Turns a chat answer into a protocol draft she can read, change and choose to keep. No network code, no model calls.

A draft is all this makes: only she moves one into the library. Each line keeps its cited sources, and a line with no
source, or an amount its source doesn't hold, is flagged exactly as in a researched protocol.
"""

import re

from momllm.core.claims import check_claim, cited_numbers, strip_citations
from momllm.core.library import Passage
from momllm.core.protocols import Citation, Claim, Protocol, ProtocolLibrary, Section, slugify

HEADING = re.compile(r"^\*\*([^*\n]+?)\*\*:?$")
LIST_MARK = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
SEPARATOR = re.compile(r"^\|?[\s:|-]+\|?$")
MAIN_SECTION = "From this answer"
SAFETY_SECTION = "Safety and evidence"


def _lines(text: str) -> list[tuple[str, bool]]:
    """Each point of the answer as (text, is_heading). A table row becomes one line, led by its label."""
    raw = [line.strip() for line in text.splitlines()]
    points: list[tuple[str, bool]] = []
    for i, line in enumerate(raw):
        if not line or SEPARATOR.match(line) and "|" in line:
            continue
        if line.startswith("|"):
            if i + 1 < len(raw) and SEPARATOR.match(raw[i + 1]) and "|" in raw[i + 1]:
                continue  # the header row
            cells = [c.strip() for c in line.strip("|").split("|") if c.strip()]
            points.append((f"{cells[0]}: {'; '.join(cells[1:])}" if len(cells) > 1 else "".join(cells), False))
        elif heading := HEADING.match(line):
            points.append((heading.group(1), True))
        else:
            points.append((LIST_MARK.sub("", line), False))
    return points


def _sources(citations: list[dict]) -> list[Passage]:
    """Passages in citation-number order, with blanks where a number wasn't cited, so [n] finds its own."""
    by_number = {c["number"]: c for c in citations}
    blank = {"title": "", "page": "", "section": "", "excerpt": ""}
    return [
        Passage(
            title=(c := by_number.get(n, blank))["title"],
            page=c["page"],
            section=c["section"],
            text=c.get("excerpt") or "",
            similarity=1.0,
        )
        for n in range(1, max(by_number, default=0) + 1)
    ]


def _claim(line: str, citations: list[dict], passages: list[Passage]) -> Claim:
    by_number = {c["number"]: c for c in citations}
    cited = [by_number[n] for n in cited_numbers(line, len(passages)) if n in by_number]
    return Claim(
        text=strip_citations(line).replace("**", "").strip(),
        citations=[
            Citation(
                title=c["title"] or "Untitled source",
                url=c.get("url", ""),
                page=c.get("page", ""),
                section=c.get("section", ""),
                evidence=c.get("evidence", ""),
                excerpt=c.get("excerpt") or "",
            )
            for c in cited
        ],
        flags=check_claim(line, passages),
    )


def _free_name(library: ProtocolLibrary, base: str) -> str:
    name, n = base, 1
    while library.is_saved(name) or library.is_draft(name):
        n += 1
        name = f"{base}-{n}"
    return name


def draft_from_answer(question: str, title: str, answer: dict, library: ProtocolLibrary) -> Protocol:
    """Saves the answer as a new draft, never over an existing protocol."""
    citations = answer.get("citations", [])
    passages = _sources(citations)
    sections: list[Section] = []
    for text, is_heading in _lines(answer.get("answer", "")):
        if is_heading:
            sections.append(Section(heading=text))
            continue
        if not sections:
            sections.append(Section(heading=MAIN_SECTION))
        sections[-1].claims.append(_claim(text, citations, passages))
    if note := [_claim(text, citations, passages) for text, _ in _lines(answer.get("safety_note", ""))]:
        sections.append(Section(heading=SAFETY_SECTION, claims=note))
    sections = [s for s in sections if s.claims]
    summary = sections[0].claims[:1] if sections else []
    name = _free_name(library, slugify(title or question))
    return library.save_draft(Protocol(name=name, title=title or question, topic=question, summary=summary, sections=sections))
