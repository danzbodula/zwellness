"""Layout clean-up every answer goes through, whatever wrote it. No network code, no model calls.

Small models bold nearly every noun, which leaves nothing standing out. Claude bolds the few words that settle the
answer, so this keeps bold where it guides the eye and drops the rest:
- a table row keeps bold in its first cell, the row's label, and nowhere else;
- a list item keeps its lead words (the first bold span) and nothing more;
- a paragraph keeps its first MAX_PARAGRAPH_BOLD bold spans.
"""

import re

from momllm.core.hedging import drop_referral_clause

BOLD =re.compile(r"\*\*([^*\n]+?)\*\*")
LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
MAX_PARAGRAPH_BOLD = 2


def _keep_first(text: str, keep: int) -> str:
    count = 0

    def one(match: re.Match) -> str:
        nonlocal count
        count += 1
        return match.group(0) if count <= keep else match.group(1)

    return BOLD.sub(one, text)


def _table_row(line: str) -> str:
    cells = line.split("|")
    # cells[0] is what precedes the first pipe; the row's label is the first real cell
    first = next((i for i, c in enumerate(cells) if c.strip()), None)
    return "|".join(c if i == first else BOLD.sub(r"\1", c) for i, c in enumerate(cells))


def thin_bold(text: str) -> str:
    """Bold only where it guides the eye: row labels, list leads and a couple of words per paragraph."""
    out: list[str] = []
    paragraph_bold = 0
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            paragraph_bold = 0
            out.append(line)
        elif stripped.startswith("|"):
            out.append(_table_row(line))
        elif LIST_ITEM.match(line):
            out.append(_keep_first(line, 1))
        elif BOLD.fullmatch(stripped) or (stripped.startswith("**") and stripped.endswith(("**", "**:"))):
            out.append(line)  # a bold line on its own is a small heading
        else:
            spans = len(BOLD.findall(line))
            keep = max(0, MAX_PARAGRAPH_BOLD - paragraph_bold)
            out.append(_keep_first(line, keep))
            paragraph_bold += min(spans, keep)
    return "\n".join(out)


EMPTY_CELL = re.compile(
    r"^(?:\(?general\)?|not in your sources(?: \(general\))?|not specified|not provided|n/?a|[-–—]*)$", re.IGNORECASE
)
SEPARATOR = re.compile(r"^\|?[\s:|-]+\|?$")
PLACEHOLDER = re.compile(r"\s*\[n\]")
# A site's own product: first-person selling, or a capitalized product name sold by the scoop. Ingredients stay.
SELLING = re.compile(r"\bI (?:have|get|put|start) (?:my |all my )?(?:clients|patients) (?:use|using|on|take|taking)\b", re.IGNORECASE)
PRODUCT = re.compile(r"\b(?:[A-Z][\w'-]+[ -]){1,4}(?:Protein|Powder|Blend|Complex|Shake|Cleanse|Greens)\b")
SCOOP = re.compile(r"\bscoops?\b", re.IGNORECASE)
LONE_BOLD = re.compile(r"^\*\*[^*\n]+\*\*:?$")
MIN_REPEAT = 60  # characters; short lines repeat by design


def _cells(line: str) -> list[str]:
    return [BOLD.sub(r"\1", c).strip() for c in line.strip().strip("|").split("|")]


def _drop_empty_rows(text: str) -> str:
    """A table row with nothing in it but "(general)" or "not in your sources" tells her nothing. A table left with
    no rows goes too."""
    out: list[str] = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        if not (lines[i].lstrip().startswith("|") and i + 1 < len(lines) and SEPARATOR.match(lines[i + 1].strip())):
            out.append(lines[i])
            i += 1
            continue
        head = lines[i:i + 2]
        i += 2
        rows = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            if not all(EMPTY_CELL.match(c) for c in _cells(lines[i])[1:]):
                rows.append(lines[i])
            i += 1
        if rows:
            out += head + rows
    return "\n".join(out)


def _is_sales(sentence: str) -> bool:
    return bool(SELLING.search(sentence) or (PRODUCT.search(sentence) and SCOOP.search(sentence)))


def _drop_sales(text: str) -> str:
    """Removes a sentence that sells a site's own product, and a small heading left with nothing under it."""
    paragraphs: list[str] = []
    for paragraph in text.split("\n\n"):
        lines: list[str] = []
        removed = False
        for line in paragraph.split("\n"):
            if line.lstrip().startswith("|") or not _is_sales(line):
                lines.append(line)
                continue
            removed = True
            if rest := " ".join(s for s in re.split(r"(?<=[.!?])\s+", line) if not _is_sales(s)).strip():
                if not LIST_ITEM.match(line) or LIST_ITEM.match(rest):
                    lines.append(rest)
        kept = "\n".join(lines).strip()
        if removed and (not kept or LONE_BOLD.match(kept)):
            if not kept and paragraphs and LONE_BOLD.match(paragraphs[-1].strip()):
                paragraphs.pop()
            continue
        paragraphs.append(paragraph if not removed else kept)
    return "\n\n".join(paragraphs)


def _drop_repeats(text: str) -> str:
    """A block the model printed twice appears once."""
    seen: set[str] = set()
    kept: list[str] = []
    for paragraph in text.split("\n\n"):
        key = re.sub(r"[^a-z0-9]+", "", paragraph.lower())
        if len(key) >= MIN_REPEAT and key in seen:
            continue
        seen.add(key)
        kept.append(paragraph)
    return "\n\n".join(kept)


def tidy_answer(text: str) -> str:
    """Everything a small model leaves behind that a practitioner shouldn't have to read past."""
    return thin_bold(_drop_repeats(_drop_empty_rows(_drop_sales(PLACEHOLDER.sub("", drop_referral_clause(text)))))).strip()
