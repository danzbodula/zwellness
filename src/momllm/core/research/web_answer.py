"""Answers a chat question from live web pages, in rounds, until one settles it.

This lives in the research package and never sees notes, labs, chats or corrections. It is given one
question: what she typed with Search mode on. The writer model plans the searches, the engine reads the
pages (robots.txt, caching and fallbacks stay in the engine), and the writer answers from them.

A second round runs only when the first answer isn't definitive, or when a question asks for a dose and the
answer holds no number. After the last round it says plainly that it found no definitive answer, instead of
stretching what it has. The prompts are config\\prompts\\web_plan.md, web_answer.md and web_refine.md.
"""

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlsplit

from momllm.config import Settings
from momllm.core.errors import AppError
from momllm.core.hedging import asks_for_dose, mentions_dose
from momllm.core.llm import ModelClient
from momllm.core.flags import load_word_list
from momllm.core.research.gate import DATE, EMAIL, PATIENT_WORDS, UNIT_VALUE
from momllm.core.research.websearch import Cancelled, WebSearch, WebSearchError
from momllm.core.sites import SiteDirectory
from momllm.core.terms import Terms

log = logging.getLogger("momllm")

VERDICTS = {"definitive", "partial", "none"}
MIN_CALL_SECONDS = 5  # an engine call started just before the limit still gets a moment to finish

# Her site directory decides what a site is; these only decide which allowed kind is read first. At her usual
# lean, holistic pages fill the round before research, and conventional pages only top up a thin result. At a
# lean below 5 she has asked for the conventional side, and the order follows her.
HOLISTIC_FIRST = {"holistic": 0, "research": 1, "conventional": 2, "mixed": 3, "contested": 4}
CONVENTIONAL_FIRST = {"conventional": 0, "research": 1, "holistic": 2, "mixed": 3, "contested": 4}
QUESTION_SCHEMA = {"type": "array", "items": {"type": "string"}}
ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string"},
        "answer": {"type": "string"},
        "detail": {"type": "string"},
        "safety_note": {"type": "string"},
        "missing": {"type": "string"},
        "title": {"type": "string"},
    },
    "required": ["verdict", "answer", "detail", "safety_note", "missing", "title"],
}
FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*|\s*```\s*$")


@dataclass
class WebSource:
    number: int
    title: str
    url: str
    text: str
    site: str
    category: str
    evidence: str
    page: str = ""
    section: str = ""
    round: int = 1


@dataclass
class WebFinding:
    answer: str = ""
    safety_note: str = ""
    verdict: str = "none"
    missing: str = ""
    title: str = ""
    queries: list[str] = field(default_factory=list)
    sources: list[WebSource] = field(default_factory=list)
    rounds: int = 0
    elapsed: float = 0.0
    settled: bool = False  # the answer settles the question asked, even if a secondary detail is missing
    confirm: list[str] = field(default_factory=list)  # searches held for her tap; none of them has been sent


class WebAnswerer:
    def __init__(
        self,
        settings: Settings,
        engine: WebSearch,
        sites: SiteDirectory,
        models: ModelClient,
        site_index=None,
        local_search: Callable[[str], tuple[list, bool]] | None = None,
        known_word: Callable[[str], bool] | None = None,
    ) -> None:
        self.settings = settings
        self.engine = engine
        self.sites = sites
        self.models = models
        self.site_index = site_index  # the downloaded holistic articles, searched on this PC first
        self.local_search = local_search  # her shelves and site articles, searched before any query leaves
        self.known_word = known_word  # whether a word appears in her own library: such a word is no stranger
        self._vocabulary: set[str] | None = None
        self._stopping = False

    def stop(self) -> None:
        """Her Stop button: the answer ends at its next step. A page being written finishes its sentence first."""
        self._stopping = True

    def answer(
        self, question: str, step: Callable[[str], None] | None = None, approved: list[str] | None = None
    ) -> WebFinding:
        """`approved` holds the searches she was shown and tapped to send. They are sent as she saw them, after the
        same check for personal details as any other, and no new search is planned in their place."""
        question = " ".join(question.split())
        if not question:
            raise AppError("Type a question to search for.")
        cfg = self.settings.websearch
        self._stopping = False
        started = time.monotonic()
        deadline = started + cfg.chat_limit_seconds  # past this, no further search or page read is started
        asked: list[str] = []
        sources = self._from_her_sources(question)
        seen: set[str] = {_url_key(s.url) for s in sources}
        finding = WebFinding()

        # Her own sources first: books, saved pages and the downloaded holistic articles. No query leaves the PC
        # for this part. The writer answers from them before any live search is planned.
        if sources:
            self._step(step, f"Reading {len(sources)} of your sources")
            self._step(step, "Writing the answer from your sources")
            finding = self._write(question, sources)
            if self._settled(question, finding):
                finding.settled = True
                return self._done(finding, sources, asked, started)

        if approved:
            queries = outbound([" ".join(q.split()) for q in approved])[: cfg.chat_queries]
        else:
            queries = self._plan(question, cfg.chat_queries)
            if any(self._strangers(q, question) for q in queries):
                # A word that could be a name: nothing is sent until she has seen the exact searches and tapped.
                finding = self._no_web(finding, HELD_ANSWER, HELD_MISSING)
                finding.confirm = queries
                return self._done(finding, sources, asked, started)
        if not queries:  # every query held a personal detail, so nothing is sent
            finding = self._no_web(finding, NOTHING_SAFE_ANSWER, NOTHING_SAFE_MISSING)
            return self._done(finding, sources, asked, started)
        for round_no in range(1, cfg.chat_rounds + 1):
            asked += queries
            self._step(step, f"Searching the web ({round_no} of {cfg.chat_rounds})")
            try:
                results = self._search(queries, deadline)
            except Cancelled:
                raise
            except WebSearchError as e:
                if not finding.answer:
                    raise
                finding = self._no_web(finding, "", f"The web search failed: {e.message[:160]}")
                break
            if not results:
                finding = self._no_web(
                    finding, "I couldn't find anything that answers that question.", "The searches returned no pages."
                )
                break
            ranked = self._rank(results, question)
            if not ranked:
                finding = self._no_web(
                    finding,
                    "Every page the search found was on a site your settings don't use.",
                    "No page from an allowed site came up.",
                )
                break
            self._step(step, f"Reading up to {cfg.chat_pages} pages")
            before = len(sources)
            self._read(ranked, sources, seen, round_no, question, deadline)
            if len(sources) == before:
                finding = self._no_web(
                    finding,
                    "I found pages, but none of them could be read.",
                    "None of the new pages could be read.",
                )
                break
            self._step(step, f"Writing the answer from {len(sources)} pages")
            try:
                written = self._write(question, sources)
            except Cancelled:
                raise
            except AppError:
                if not finding.answer:
                    raise
                # The answer so far stands; a failed rewrite must not throw it away.
                finding.missing = f"{finding.missing} The answer couldn't be written from the new pages.".strip()
                finding.rounds = round_no
                break
            finding = self._better(question, finding, written)
            finding.rounds = round_no
            if self._settled(question, finding):
                finding.settled = True
                break
            now = time.monotonic()
            if round_no >= cfg.chat_rounds or now - started >= cfg.chat_seconds or now >= deadline:
                break
            self._step(step, "Looking for what is still missing")
            # Her own passages were in the prompt that wrote "what is still missing", so that text may carry their
            # words. It then stays here: the next searches are planned from her question and the searches tried (D30).
            finding_for_plan = WebFinding() if any(source.round == 0 for source in sources) else finding
            # A later round is never held for a tap: a search with a new unfamiliar word is simply not sent.
            queries = [
                q for q in self._refine(question, finding_for_plan, asked, cfg.chat_queries)
                if not self._strangers(q, question, already=asked)
            ]  # fmt: skip
            if not queries:
                break

        return self._done(finding, sources, asked, started)

    def _better(self, question: str, so_far: WebFinding, written: WebFinding) -> WebFinding:
        """The answer to keep: one that settles the question, then one with something to say, then one with an amount.
        The later answer wins a tie, because it was written from more pages."""

        def rank(f: WebFinding) -> tuple:
            # An answer that doesn't settle the question isn't "definitive", whatever it calls itself: a dose question
            # answered without a dose is one. So among unsettled answers, only "has something to say" counts.
            return (self._settled(question, f), bool(f.answer) and f.verdict != "none", mentions_dose(f.answer))

        return written if not so_far.answer or rank(written) >= rank(so_far) else so_far

    @staticmethod
    def _no_web(finding: WebFinding, answer: str, missing: str) -> WebFinding:
        """A failed web round must not throw away an answer her downloaded articles already gave."""
        if not finding.answer:
            return WebFinding(answer=answer, verdict="none", missing=missing)
        finding.missing = finding.missing or missing
        if finding.verdict == "definitive":
            finding.verdict = "partial"
        return finding

    def _knows(self, word: str) -> bool:
        if self._vocabulary is None:
            cfg = self.settings
            terms = cfg.terms()
            texts = [
                *load_word_list(cfg.pipeline.word_list), *terms.framing, *terms.spellings,
                *(alias for entry in [*cfg.reference()[0], *cfg.herb_cautions()] for alias in entry["aliases"]),
                *(r.name for r in cfg.functional_ranges()), *(a for r in cfg.functional_ranges() for a in r.aliases),
                *(site["name"] for site in self.sites.sites.values()),
            ]  # fmt: skip
            self._vocabulary = {_base(t) for text in texts for t in WORD.findall(text)}
        return word in COMMON_OPENERS or word in self._vocabulary or bool(self.known_word and self.known_word(word))

    def _strangers(self, query: str, question: str, already: list[str] | None = None) -> list[str]:
        """The words in a search that could be a name. A word she has already approved in an earlier search isn't
        asked about again."""
        passed = {_base(t) for q in already or [] for t in WORD.findall(q)}
        return unfamiliar(query, question, lambda word: word in passed or self._knows(word))

    def _done(self, finding: WebFinding, sources: list[WebSource], asked: list[str], started: float) -> WebFinding:
        finding.queries = list(dict.fromkeys(asked))
        finding.sources = sources
        if not finding.rounds:
            finding.rounds = 0 if sources and not asked else 1
        finding.elapsed = round(time.monotonic() - started, 1)
        return finding

    def _from_her_sources(self, question: str) -> list[WebSource]:
        """Her shelves, saved pages and downloaded holistic articles. No query leaves the PC for this part."""
        if self.local_search is not None:
            passages, covered = self.local_search(question)
            passages = passages[:6]
        elif self.site_index is not None:
            passages, covered = self.site_index.search(question, limit=3)
        else:
            return []
        if not covered:  # a weak match would only cost a model call before any web search
            return []
        found: list[WebSource] = []
        for passage in passages:
            text = (passage.text or "").strip()
            if not text:
                continue
            url = (passage.url or "").strip()
            if url:
                host = (urlsplit(url).hostname or "").lower()
                category = self.sites.category_of(host)
                site = self.sites.site_name(host)
                evidence = passage.evidence or self.sites.labels.get(category, self.sites.labels["unknown"])
            else:  # a book or a protocol copy: hers, with a page or section instead of a link
                category, site = "yours", ""
                evidence = passage.evidence or "Her reference book"
            found.append(
                WebSource(
                    number=len(found) + 1,
                    title=(passage.title or url or "Her source")[:300],
                    url=url,
                    text=text[: self.settings.websearch.chat_page_chars],
                    site=site,
                    category=category,
                    evidence=evidence,
                    page=passage.page or "",
                    section=passage.section or "",
                    round=0,
                )
            )
        return found

    # ---- The two model calls ----

    def _plan(self, question: str, count: int) -> list[str]:
        messages = [
            {"role": "system", "content": _filled(self.settings.prompt("web_plan"), count)},
            {"role": "user", "content": f"Question: {question}"},
        ]
        raw = self.models.chat(messages, max_tokens=250, temperature=0.2, schema=QUESTION_SCHEMA, role="writer")
        # The question itself goes out only if planning failed and it passes the same check as any query.
        return outbound(_queries(raw, count * 3))[:count] or outbound([question])

    def _refine(self, question: str, finding: WebFinding, tried: list[str], count: int) -> list[str]:
        missing = finding.missing or "a direct answer to the question"
        messages = [
            {"role": "system", "content": _filled(self.settings.prompt("web_refine"), count)},
            {
                "role": "user",
                "content": f"Question: {question}\n\nAlready searched: {'; '.join(dict.fromkeys(tried))}\n\n"
                f"What is still missing: {missing}",
            },
        ]
        raw = self.models.chat(messages, max_tokens=250, temperature=0.2, schema=QUESTION_SCHEMA, role="writer")
        return outbound(_queries(raw, count * 3))[:count]

    def _write(self, question: str, sources: list[WebSource]) -> WebFinding:
        context = self._context(sources)
        messages = [
            {"role": "system", "content": self.settings.prompt("web_answer")},
            {"role": "user", "content": f"<question>\n{question}\n</question>\n\n<sources>\n{context}\n</sources>"},
        ]
        raw = self.models.chat(
            messages,
            max_tokens=self.settings.websearch.chat_answer_tokens,
            temperature=0.3,
            schema=ANSWER_SCHEMA,
            role="writer",
        )
        return _finding(raw)

    def expand(self, question: str, short_answer: str, sources: list[dict]) -> str:
        """Writes the whole protocol from the sources saved with the short answer. No new search: the pages
        are the same ones the answer already cited, so this is a longer reading of the same evidence."""
        blocks: list[str] = []
        used = 0
        for source in sources:
            text = str(source.get("text") or "").strip()
            if not text:
                continue
            title = str(source.get("title") or "").replace('"', "'").replace("\n", " ")
            block = (
                f'<source number="{source.get("number", "")}" title="{title}">\n'
                f'URL: {source.get("url", "")}\n{text[:4000]}\n</source>'
            )
            if blocks and used + len(block) > self.settings.websearch.chat_expand_chars:
                break
            blocks.append(block)
            used += len(block)
        if not blocks:
            raise AppError("There are no saved sources to expand that answer from.")
        messages = [
            {"role": "system", "content": self.settings.prompt("web_expand")},
            {
                "role": "user",
                "content": f"<question>\n{question}\n</question>\n\n"
                f"<short_answer>\n{short_answer}\n</short_answer>\n\n"
                f"<sources>\n{chr(10).join(blocks)}\n</sources>",
            },
        ]
        raw = self.models.chat(
            messages,
            max_tokens=self.settings.websearch.chat_expand_tokens,
            temperature=0.3,
            role="writer",
        )
        return _clean_text(_tidy_tables(raw.strip()))

    def _context(self, sources: list[WebSource]) -> str:
        """Her own sources first, then the web pages. Within each, pages that give amounts come first, so a dosing
        table isn't cut off by a page of background."""
        blocks: list[str] = []
        used = 0
        for source in sorted(sources, key=lambda s: (s.round != 0, not mentions_dose(s.text), -s.round, s.number)):
            title = source.title.replace('"', "'").replace("\n", " ")
            block = f'<source number="{source.number}" title="{title}">\nURL: {source.url}\n{source.text}\n</source>'
            if blocks and used + len(block) > self.settings.websearch.chat_context_chars:
                break
            blocks.append(block)
            used += len(block)
        return "\n\n".join(blocks)

    # ---- Search and read ----

    def _search(self, queries: list[str], deadline: float) -> list:
        found: list = []
        first_error: WebSearchError | None = None
        for sent, query in enumerate(queries):
            if self._stopping:  # her Stop button: no further search leaves
                raise Cancelled("Stopped.")
            left = deadline - time.monotonic()
            if left <= 0 and sent:  # time is up: the round goes on with what the first search found
                break
            try:
                found += self.engine.search(query, top=8, seconds=max(left, MIN_CALL_SECONDS))
            except Cancelled:
                raise
            except WebSearchError as e:
                first_error = first_error or e
                log.warning("Web chat: one search failed (%s)", type(e).__name__)
        if not found and first_error is not None:
            raise first_error
        return found

    def _rank(self, results: list, question: str) -> list:
        """Her settings first: a blocked site or a switched-off kind is dropped, an unlisted site only when she
        allows unlisted ones. A result must also be about the question: its title or snippet holds the longest
        subject word, or two of the subject words. That keeps a page about "chronic" from standing in for chronic
        constipation, which is what a search backend can return. Among what remains, holistic pages come first."""
        prefs = self.sites.prefs()
        order = HOLISTIC_FIRST if prefs.lean >= 5 else CONVENTIONAL_FIRST
        terms = Terms(question, self.settings.terms())
        subject = [w for w in terms.words if w not in terms.config.framing] or terms.words
        longest = max(subject, key=len) if subject else ""
        ranked: list[tuple[int, int, object]] = []
        for index, result in enumerate(results):
            held = terms.subject_matches(f"{result.title or ''} {result.snippet or ''}")
            if longest and longest not in held and len(held) < 2:
                continue
            host = (urlsplit(result.url or "").hostname or "").lower()
            category = self.sites.category_of(host)
            # An unlisted site is read in Search mode, after every listed one and marked "Unrated website" (the
            # developer's decision, 8 November 2026: most good holistic results come from practitioners not in her
            # directory). A site or category she blocked is still never read.
            unlisted_ok = category == "unknown" and not self._blocked(host, prefs)
            if self.sites.site_weight(host, prefs) <= 0 and not unlisted_ok:
                continue
            ranked.append((order.get(category, 9), index, result))
        ranked.sort(key=lambda item: (item[0], item[1]))
        return [result for _, _, result in ranked]

    @staticmethod
    def _blocked(host: str, prefs) -> bool:
        bare = host.removeprefix("www.")
        return "unknown" in prefs.blocked or any(b in (host, bare) or b.removeprefix("www.") == bare for b in prefs.blocked)

    def _read(
        self, results: list, sources: list[WebSource], seen: set[str], round_no: int, question: str, deadline: float
    ) -> None:
        taken = tried = 0
        cfg = self.settings.websearch
        for result in results:
            if taken >= cfg.chat_pages or tried >= cfg.chat_pages * 2:
                break
            left = deadline - time.monotonic()
            if left <= 0 and taken:  # time is up: the answer is written from the pages already read
                break
            url = (result.url or "").strip()
            key = _url_key(url)
            if not url or key in seen:
                continue
            seen.add(key)
            title = (result.title or "").strip() or url
            text = (result.snippet or "").strip()
            tried += 1
            try:
                page = self.engine.fetch(url, cfg.chat_fetch_chars, seconds=max(left, MIN_CALL_SECONDS))
                title = (page.title or "").strip() or title
                text = (page.text or "").strip() or text
            except Cancelled:
                raise
            except WebSearchError as e:
                log.warning("Web chat: one page couldn't be read (%s)", type(e).__name__)
            if not text or NO_CONTENT.search(title):  # a site that turned the reader away is left alone
                continue
            host = (urlsplit(url).hostname or "").lower()
            category = self.sites.category_of(host)
            sources.append(
                WebSource(
                    number=len(sources) + 1,
                    title=title[:300],
                    url=url,
                    text=best_parts(text, question, cfg.chat_page_chars, self.settings),
                    site=self.sites.site_name(host),
                    category=category,
                    evidence=self.sites.labels.get(category, self.sites.labels["unknown"]),
                    round=round_no,
                )
            )
            taken += 1

    # ---- What counts as settled ----

    @staticmethod
    def _settled(question: str, finding: WebFinding) -> bool:
        # A dose question is settled by its dose. A partial answer that gives concrete doses is settled enough
        # too: the missing detail (a second herb's amount, the diet phase's length) belongs in a footnote, not
        # under a "No definitive answer found" banner over a usable protocol.
        if asks_for_dose(question):
            return mentions_dose(finding.answer)
        if finding.verdict == "definitive":
            return True
        return finding.verdict == "partial" and mentions_dose(finding.answer)

    def _step(self, step: Callable[[str], None] | None, text: str) -> None:
        if self._stopping:
            raise Cancelled("Stopped.")
        if step:
            step(text)


NO_CONTENT = re.compile(
    r"^\s*(?:just a moment|attention required|access denied|forbidden|page not found|404\b|not found\b|are you a robot"
    r"|checking your browser|verify you are human|recaptcha)",
    re.IGNORECASE,
)
PIECE_CHARS = 900


def _pieces(text: str) -> list[str]:
    """A page in paragraphs of a readable size. Some pages come back as one long line, so those are split by sentence."""
    pieces: list[str] = []
    for paragraph in re.split(r"\n\s*\n|\n", text):
        paragraph = paragraph.strip()
        while len(paragraph) > PIECE_CHARS:
            cut = paragraph.rfind(". ", 0, PIECE_CHARS)
            cut = cut + 1 if cut > 0 else PIECE_CHARS
            pieces.append(paragraph[:cut].strip())
            paragraph = paragraph[cut:].strip()
        if paragraph:
            pieces.append(paragraph)
    return pieces


def best_parts(text: str, question: str, limit: int, settings: Settings) -> str:
    """The opening of a page and its most useful paragraphs, in page order. A dosing table is usually far below the
    introduction, so the first few thousand characters of a page often hold no answer."""
    if len(text) <= limit:
        return text
    pieces = _pieces(text)
    terms = Terms(question, settings.terms())
    score = [2.0 * terms.subject_share(p) + (2.0 if mentions_dose(p) else 0.0) for p in pieces]
    chosen = {0}
    used = len(pieces[0])
    for i in sorted(range(1, len(pieces)), key=lambda n: (-score[n], n)):
        if score[i] <= 0:
            break
        if used + len(pieces[i]) <= limit:
            chosen.add(i)
            used += len(pieces[i]) + 2
    return "\n\n".join(pieces[i] for i in sorted(chosen))


MOJIBAKE = {
    "â": "–",
    "â": "—",
    "â": "’",
    "â": "‘",
    "â": "“",
    "â": "”",
    "â¦": "…",
    "Â ": " ",
}


def _clean_text(text: str) -> str:
    """Undoes the common UTF-8-read-as-Latin-1 sequences a model copies out of a page, so a dose range reads
    as 300–400 mg and not 300â400 mg."""
    for bad, good in MOJIBAKE.items():
        text = text.replace(bad, good)
    return text


def _tidy_tables(text: str) -> str:
    """Rebuilds a malformed Markdown separator row, so a table the writer made still renders. A small model
    sometimes drops a pipe between two separator cells."""
    lines = text.splitlines()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if (
            out
            and stripped.startswith("|")
            and stripped.endswith("|")
            and "-" in stripped
            and set(stripped) <= set("|:- ")
            and out[-1].strip().startswith("|")
        ):
            columns = len([c for c in out[-1].strip().strip("|").split("|")])
            out.append("| " + " | ".join(["---"] * columns) + " |")
            continue
        out.append(line)
    return "\n".join(out)


def _filled(prompt: str, count: int) -> str:
    return prompt.replace("{count}", str(count)).replace("{today}", date.today().isoformat())


def _url_key(url: str) -> str:
    return urlsplit(url)._replace(fragment="").geturl().rstrip("/").lower()


# Every Search-mode query is checked before it leaves: a chat question can mention a client, and the model that
# plans the queries can copy a name, an age or a lab value into one. A query with any of these is dropped, never sent.
AGE = re.compile(r"\b\d{1,3}\s*(?:-|\s)?(?:y/?o|yrs?|years?)(?:\s*old)?\b|\baged?\s+\d{1,3}\b", re.IGNORECASE)
TITLE = re.compile(r"\b(?:mrs?|ms|miss|mx|dr)\.?\s+[A-Z][a-z]+", re.IGNORECASE)
PERSONAL = [EMAIL, DATE, UNIT_VALUE, PATIENT_WORDS, AGE, TITLE]
# A number standing alone could be a record number, a birth year or a lab value ("MRN 4471823", "TSH 6.2"), so it
# never leaves. A number inside a name is fine (B12, omega-3, 5-HTP), and so is one that names a kind of condition.
LONE_NUMBER = re.compile(r"(?<![A-Za-z0-9-])\d+(?:[.,]\d+)?(?![A-Za-z0-9-])")
NAMED_NUMBER = re.compile(r"\b(?:type|stage|grade|phase|class)\s+\d\b", re.IGNORECASE)
HELD_ANSWER = "I haven't searched yet."
HELD_MISSING = (
    "Nothing was sent: a search holds a word I don't recognise, and it could be a name. "
    "Look at the exact searches, and send them if they're fine."
)
# A word, with its possessive if it has one, so "Hashimoto's" is one word and "Epstein-Barr" is two.
WORD = re.compile(r"[A-Za-z]+(?:['\u2019][A-Za-z]+)?")
# Words a question starts with. They are capitalised by position, not because they name anyone.
COMMON_OPENERS = frozenset(
    "a an and any are as at best can compare could describe did do does explain find for from give has have how i if "
    "in is it list my natural of on or please should show tell the there these this those to what when where which "
    "who why will with would".split()
)


def _base(token: str) -> str:
    return re.sub(r"['\u2019]s?$", "", token).lower()


def _capitalised(token: str) -> bool:
    # A short all-capitals word is an abbreviation (MCAS, TSH, SIBO), not a name.
    return len(token) > 1 and token[0].isupper() and not (token.isupper() and len(token) <= 5)


def unfamiliar(query: str, question: str, known: Callable[[str], bool]) -> list[str]:
    """The words in a search that could be a person's name: capitalised, here or where she typed them in her
    question, and not known. A backstop, like every check here: a name typed in lower case passes."""
    typed = {_base(t) for t in WORD.findall(question) if _capitalised(t)}
    return [
        token for token in WORD.findall(query)
        if (_capitalised(token) or _base(token) in typed) and len(token) > 1 and not known(_base(token))
    ]  # fmt: skip
NOTHING_SAFE_ANSWER = (
    "Nothing was searched: your question has a detail that can't leave this computer (a name, an age, a date or a "
    "measured value). Ask it again without that detail, or turn Search off to use your own sources."
)
NOTHING_SAFE_MISSING = "Every search would have sent a personal detail, so none was sent."


def outbound(queries: list[str]) -> list[str]:
    """The queries that hold no personal detail. The rest are dropped, and only their count is logged."""
    safe = [
        q for q in queries
        if not any(p.search(q) for p in PERSONAL) and not LONE_NUMBER.search(NAMED_NUMBER.sub(" ", q))
    ]  # fmt: skip
    if len(safe) < len(queries):
        log.warning("Web chat: %d search(es) held a personal detail and weren't sent", len(queries) - len(safe))
    return safe


def _queries(raw: str, count: int) -> list[str]:
    data = _json(raw)
    if isinstance(data, dict):
        data = data.get("queries")
    if not isinstance(data, list):
        return []
    found: list[str] = []
    for item in data:
        if not isinstance(item, str):
            continue
        query = " ".join(item.split())
        if 2 < len(query) <= 200 and query not in found:
            found.append(query)
    return found[:count]


def _finding(raw: str) -> WebFinding:
    data = _json(raw)
    if not isinstance(data, dict):
        prose = raw.strip()
        if prose[:1] in {"{", "["}:
            return WebFinding(verdict="none", missing="The answer wasn't readable.")
        return WebFinding(answer=prose, verdict="partial", missing="The answer wasn't structured.")
    verdict = str(data.get("verdict", "")).strip().lower()
    if verdict not in VERDICTS:
        verdict = "partial"
    answer = str(data.get("answer", "")).strip()
    detail = str(data.get("detail", "")).strip()
    missing = str(data.get("missing", "")).strip()
    if detail and detail != answer:
        answer = f"{answer}\n\n{detail}".strip()
    if not answer:
        verdict, missing = "none", missing or "The answer was empty."
    if verdict == "definitive" and missing:
        verdict = "partial"
    return WebFinding(
        answer=answer,
        safety_note=str(data.get("safety_note", "")).strip(),
        verdict=verdict,
        missing=missing,
        title=" ".join(str(data.get("title", "")).split())[:60],
    )


def _json(raw: str):
    """Reads the model's JSON, with or without a code fence. None when it isn't JSON."""
    text = FENCE.sub("", raw.strip())
    first = text.lstrip()[:1]
    opener, closer = ("[", "]") if first == "[" else ("{", "}")
    start, end = text.find(opener), text.rfind(closer)
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except ValueError:
        return None
