"""The cross-vetted rating (D32): how many independent sources really back each statement in an answer.

Every source is checked on its own against each statement. The model only says whether one passage supports one
statement; code checks doses, counts independent sources and applies the rules in config\\vetting.toml, so the model
can never set a rating. This module may read chat answers, so it has no network code and is on the guard list.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from momllm.config import Settings, VettingRules
from momllm.core.claims import CITATION
from momllm.core.library import Library, Passage
from momllm.core.llm import ModelClient
from momllm.core.sites import RELIABLE, Prefs, SiteDirectory
from momllm.core.terms import Terms

SUPPORTS = "supports"
CONTRADICTS = "contradicts"
UNRELATED = "unrelated"
UNCLEAR = "unclear"  # the model's reply couldn't be read, so the source doesn't count
DOSE_MISSING = "dose_missing"  # code found the statement's dose isn't in this passage

CROSS_VETTED = "cross_vetted"
CORROBORATED = "corroborated"
SINGLE_SOURCE = "single_source"
DISPUTED = "disputed"
NOT_CONFIRMED = "not_confirmed"  # it cites a source, but no source checked backs it
NOT_VETTED = "not_vetted"  # general knowledge, or no source to check
RATINGS = (CROSS_VETTED, CORROBORATED, SINGLE_SOURCE, DISPUTED, NOT_CONFIRMED, NOT_VETTED)

VERDICT_SCHEMA = {
    "type": "object",
    "properties": {"quote": {"type": "string"}, "verdict": {"type": "string", "enum": [SUPPORTS, CONTRADICTS, UNRELATED]}},
    "required": ["quote", "verdict"],
}
MIN_WORDS = 4
MIN_QUOTE_WORDS = 4
SHINGLE_WORDS = 5
UNITS = {
    "mg": "mg", "milligram": "mg", "milligrams": "mg", "mcg": "mcg", "µg": "mcg", "microgram": "mcg", "micrograms": "mcg",
    "g": "g", "gram": "g", "grams": "g", "kg": "kg", "ml": "ml", "l": "l", "iu": "iu", "drop": "drop", "drops": "drop",
    "tsp": "tsp", "teaspoon": "tsp", "teaspoons": "tsp", "tbsp": "tbsp", "tablespoon": "tbsp", "tablespoons": "tbsp",
    "cup": "cup", "cups": "cup", "cap": "capsule", "caps": "capsule", "capsule": "capsule", "capsules": "capsule",
    "tablet": "tablet", "tablets": "tablet",
}  # fmt: skip
NUMBER = r"\d+(?:[.,]\d+)?"
AMOUNT = re.compile(
    rf"(?<![\d.,])({NUMBER})(?:\s*(?:-|–|—|to)\s*({NUMBER}))?\s*({'|'.join(sorted(UNITS, key=len, reverse=True))})\b",
    re.IGNORECASE,
)
TABLE_RULE = re.compile(r"^\|?[\s:|-]+\|?$")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
LABEL = re.compile(r"^(?:watch out|tip|note)\s*:\s*", re.IGNORECASE)
GENERAL = re.compile(r"^general knowledge\s*:", re.IGNORECASE)
LIST_MARK = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
NOT_A_FACT = {"not in your sources", "not specified", "none", "n/a", "-", "—"}


@dataclass
class Statement:
    text: str
    cited: list[int]
    general: bool = False

    @property
    def amounts(self) -> set[tuple[str, str]]:
        return amounts(self.text)


@dataclass
class Result:
    """One source's own check against one statement."""

    title: str
    url: str
    page: str
    kind: str
    key: str  # sources sharing a key are one source
    level: str
    counts: bool  # contested sites are shown but never count as support
    verdict: str
    text: str
    quote: str = ""


def _number(value: str) -> str:
    value = value.replace(",", "")
    return value.rstrip("0").rstrip(".") if "." in value else value


def amounts(text: str) -> set[tuple[str, str]]:
    """Every number-and-unit in a text, in one spelling, with both ends of a range."""
    found = set()
    for low, high, unit in AMOUNT.findall(text):
        canon = UNITS[unit.lower()]
        found.add((_number(low), canon))
        if high:
            found.add((_number(high), canon))
    return found


def _clean(text: str) -> str:
    plain = re.sub(r"\s*" + CITATION.pattern, "", text.replace("**", "").replace("*", ""))
    return " ".join(plain.split()).strip(" :;,")


def _cited(text: str) -> list[int]:
    return sorted({int(n) for group in CITATION.findall(text) for n in group.split(",")})


def _sentence(raw: str, general: bool) -> Statement | None:
    text = LABEL.sub("", _clean(raw))
    if len(text.split()) < MIN_WORDS:
        return None
    return Statement(text=text, cited=_cited(raw), general=general)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _table_rows(lines: list[str], start: int) -> tuple[list[Statement], int]:
    """A row is split by column, so a dose in one cell is its own statement. Returns the row and where the table ends."""
    headers = [_clean(c) for c in _cells(lines[start])]
    found: list[Statement] = []
    index = start + 2
    while index < len(lines) and lines[index].strip().startswith("|"):
        cells = _cells(lines[index])
        label = next((_clean(c) for c in cells if _clean(c)), "")
        for column, cell in enumerate(cells):
            value = _clean(cell)
            if not value or value == label or value.lower() in NOT_A_FACT:
                continue
            header = headers[column] if column < len(headers) else ""
            text = f"{label}, {header.lower()}: {value}" if header else f"{label}: {value}"
            found.append(Statement(text=text, cited=_cited(cell)))
        index += 1
    return found, index


def split_statements(answer: str) -> list[Statement]:
    """The answer's checkable statements, in order. Done in code so the model can't choose what gets checked."""
    lines = answer.splitlines()
    found: list[Statement] = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if line.startswith("|") and index + 1 < len(lines) and TABLE_RULE.match(lines[index + 1].strip()):
            rows, index = _table_rows(lines, index)
            found += rows
            continue
        index += 1
        if not line or line.startswith("#") or line.startswith("|"):
            continue
        line = LIST_MARK.sub("", line)
        general = bool(GENERAL.match(_clean(line)))
        if general:
            line = re.sub(r"^\W*general knowledge\W*", "", line, flags=re.IGNORECASE)
        for raw in SENTENCE_END.split(line):
            if statement := _sentence(raw, general):
                found.append(statement)
    return found


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def _quoted(quote: str, passage: str) -> bool:
    """The quoted sentence really is in the passage, word for word, ignoring punctuation and capitals."""
    words = _words(quote)
    return len(words.split()) >= MIN_QUOTE_WORDS and f" {words} " in f" {_words(passage)} "


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", text.lower())
    return {tuple(words[i : i + SHINGLE_WORDS]) for i in range(max(0, len(words) - SHINGLE_WORDS + 1))}


def _copied(a: str, b: str, overlap: float) -> bool:
    """Copied or syndicated text: most of the shorter passage appears in the longer one."""
    first, second = _shingles(a), _shingles(b)
    return bool(first and second) and len(first & second) / min(len(first), len(second)) >= overlap


def independent_groups(results: list[Result], overlap: float) -> list[list[Result]]:
    """Same owner, or copied text, counts as one source."""
    groups: list[list[Result]] = []
    for result in results:
        joined = [g for g in groups if any(r.key == result.key or _copied(r.text, result.text, overlap) for r in g)]
        merged = [result, *[r for g in joined for r in g]]
        groups = [g for g in groups if g not in joined] + [merged]
    return groups


def rate(results: list[Result], rules: VettingRules) -> tuple[str, int, int]:
    """The rating, the count of independent supporting sources, and how many of those are reliable."""
    support = [r for r in results if r.verdict == SUPPORTS and r.counts]
    groups = independent_groups(support, rules.duplicate_overlap)
    reliable = sum(1 for g in groups if any(r.level == RELIABLE for r in g))
    if any(r.verdict == CONTRADICTS and r.counts and r.level == RELIABLE for r in results):
        return DISPUTED, len(groups), reliable
    if len(groups) >= rules.cross_vetted_sources and reliable >= rules.cross_vetted_reliable:
        return CROSS_VETTED, len(groups), reliable
    if len(groups) >= rules.corroborated_sources:
        return CORROBORATED, len(groups), reliable
    if len(groups) == 1:
        return SINGLE_SOURCE, 1, reliable
    return NOT_CONFIRMED, 0, 0


class Vetter:
    def __init__(self, settings: Settings, models: ModelClient, library: Library, sites: SiteDirectory) -> None:
        self.settings = settings
        self.models = models
        self.library = library
        self.sites = sites
        self.rules = settings.vetting()

    def judge(self, statement: str, passage: str, question: str = "", role: str = "chat") -> tuple[str, str]:
        """One passage against one statement: the verdict and the sentence it rests on. The passage is data. A verdict
        counts only if code finds its quoted sentence in the passage, so the model can't claim what the page doesn't say."""
        passage = passage[: self.rules.passage_chars]
        content = f"<question>\n{question}\n</question>\n\n<statement>\n{statement}\n</statement>\n\n<passage>\n{passage}\n</passage>"
        messages = [{"role": "system", "content": self.settings.prompt("vet_source")}, {"role": "user", "content": content}]
        raw = self.models.chat(messages, max_tokens=160, temperature=0.0, schema=VERDICT_SCHEMA, role=role)
        try:
            reply = json.loads(raw)
            verdict, quote = reply.get("verdict"), str(reply.get("quote") or "").strip()
        except (ValueError, AttributeError):
            return UNCLEAR, ""
        if verdict not in (SUPPORTS, CONTRADICTS, UNRELATED):
            return UNCLEAR, ""
        if verdict == UNRELATED:
            return UNRELATED, ""
        return (verdict, quote) if _quoted(quote, passage) else (UNRELATED, "")

    def _describe(self, p: Passage, prefs: Prefs) -> dict | None:
        """Who a passage comes from. None means it isn't used: a blocked site, or her own protocol, which is built
        from these same sources and would be counting them twice."""
        if not p.url:
            if p.shelf == "Protocols":
                return None
            return {"key": f"book:{p.title.lower()}", "level": self.rules.book_level, "counts": True, "kind": p.evidence or "Her reference book"}
        host = (urlsplit(p.url).hostname or "").lower()
        if self.sites.is_blocked(host, prefs):
            return None
        category = self.sites.category_of(host)
        return {
            "key": self.sites.source_key(p.url),
            "level": self.sites.level_of(host, prefs),
            "counts": category != "contested",
            "kind": p.evidence or self.sites.label(host),
        }

    def _candidates(self, statement: Statement, answer: dict, prefs: Prefs) -> list[tuple[Passage, dict]]:
        """Up to a set number of different sources for one statement, led by any web page the answer cites for it."""
        cited = [
            Passage(title=s.get("title", ""), page="", section="", text=s.get("text", ""), similarity=0.0, shelf="Websites", url=s.get("url", ""))
            for s in answer.get("web_sources") or []
            if s.get("number") in statement.cited and s.get("text")
        ]
        found, _ = self.library.search(statement.text)
        chosen: list[tuple[Passage, dict]] = []
        seen: set[str] = set()
        for passage in [*cited, *found]:
            facts = self._describe(passage, prefs)
            if facts is None or facts["key"] in seen:
                continue
            seen.add(facts["key"])
            chosen.append((passage, facts))
            if len(chosen) == self.rules.passages_per_statement:
                break
        return chosen

    def check_statement(self, statement: Statement, answer: dict, prefs: Prefs, question: str = "") -> list[Result]:
        results = []
        for passage, facts in self._candidates(statement, answer, prefs):
            wanted = statement.amounts
            quote = ""
            if wanted and not wanted <= amounts(passage.text):
                verdict = DOSE_MISSING  # checked by code, so no model can confirm a dose the page doesn't hold
            elif Terms(statement.text, self.settings.terms()).subject_share(passage.text) < self.rules.min_word_share:
                verdict = UNRELATED  # it hardly shares the statement's words, so it isn't worth a model call
            else:
                verdict, quote = self.judge(statement.text, passage.text, question)
            results.append(Result(passage.title, passage.url, passage.page, facts["kind"], facts["key"], facts["level"], facts["counts"], verdict, passage.text, quote))
        return results

    def _which(self, statements: list[Statement]) -> set[int]:
        """Doses first, because they matter most, then the rest in reading order, up to the limit."""
        sourced = [i for i, s in enumerate(statements) if s.cited and not s.general]
        ordered = sorted(sourced, key=lambda i: (not statements[i].amounts, i))
        return set(ordered[: self.rules.max_statements])

    def vet(self, answer: dict, question: str = "") -> dict:
        statements = split_statements(answer.get("answer", ""))
        chosen = self._which(statements)
        prefs = self.sites.prefs()
        rows = []
        for index, statement in enumerate(statements):
            results = self.check_statement(statement, answer, prefs, question) if index in chosen else []
            rating, independent, reliable = rate(results, self.rules) if index in chosen else (NOT_VETTED, 0, 0)
            rows.append({
                "text": statement.text, "rating": rating, "independent": independent, "reliable": reliable,
                "dose": bool(statement.amounts),
                "sources": [
                    {"title": r.title, "url": r.url, "page": r.page, "kind": r.kind, "level": r.level, "verdict": r.verdict, "counted": r.counts, "quote": r.quote}
                    for r in results
                ],
            })  # fmt: skip
        return {"state": "done", "summary": {k: sum(1 for r in rows if r["rating"] == k) for k in RATINGS}, "statements": rows}
