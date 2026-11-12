"""Writes protocol drafts from what is on her shelves: her books, her saved pages and the cached web pages.

Nothing here searches. The approve-each-query desk is retired (D35), so a draft is as good as her library; a page she
saves from Search is on the shelves for the next one. No network code, no research client."""

import re
from datetime import UTC, datetime

from momllm.config import ProtocolSection, Settings
from momllm.core.answers import excerpt, plain
from momllm.core.claims import bullets, check_claim, cited_numbers
from momllm.core.errors import NotAllowed, NotFound
from momllm.core.library import Library, Passage
from momllm.core.llm import ModelClient
from momllm.core.memory import CorrectionStore, corrections_block
from momllm.core.protocols import (
    Citation,
    Claim,
    Protocol,
    ProtocolLibrary,
    Section,
    clean_claim,
    slugify,
    split_lead,
)
from momllm.core.tools import passage_block

NOT_COVERED = "Your library doesn't cover this section yet."


# Words too common to show a passage is about the topic ("insulin resistance" is about insulin, not resistance).
GENERIC_TOPIC_WORDS = {
    "resistance", "syndrome", "disease", "disorder", "deficiency", "health", "chronic", "condition", "support",
    "adult", "adults", "children", "women", "with", "from", "type",
}  # fmt: skip
MIN_ON_TOPIC = 2  # with fewer on-topic passages than this, all are kept rather than writing from one


def on_topic(passages: list, subject: str) -> list:
    """Drops passages that never mention the topic: an acne article ranked for "root causes" of insulin resistance
    wrote most of an earlier draft's errors."""
    words = [w for w in re.findall(r"[a-z]{4,}", subject.lower()) if w not in GENERIC_TOPIC_WORDS]
    words = words or re.findall(r"[a-z]{3,}", subject.lower())
    kept = [p for p in passages if any(w in f"{p.title} {p.section} {p.text}".lower() for w in words)]
    return kept if len(kept) >= MIN_ON_TOPIC else passages


# A point that would change a prescription is hers to decide with the prescriber: it's flagged, never just stated.
MEDICATION_CHANGE = re.compile(
    r"\b(taper|stop|discontinu|switch|reduc|lower(?:ing)? the dose|come off|wean)\w*\b[^.,;:]{0,30}?"
    r"\b(metformin|insulin|statins?|levothyroxine|medications?|meds|prescriptions?|warfarin)\b",
    re.IGNORECASE,
)


def medication_flags(text: str) -> list[str]:
    return ["changes_medication"] if MEDICATION_CHANGE.search(text) else []


DEFAULT_STYLE ='Start each bullet with what it\'s about in bold, two to four words, then a colon: "- **Berberine**: ...".'


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _citation(passage: Passage) -> Citation:
    return Citation(
        title=passage.title, url=passage.url, page=passage.page, section=passage.section, evidence=passage.evidence,
        excerpt=excerpt(passage.text),
    )  # fmt: skip


def _citations(passages: list[Passage]) -> list[Citation]:
    """Two passages from the same page are one source."""
    unique: dict[tuple[str, str, str], Citation] = {}
    for passage in passages:
        unique.setdefault((passage.title, passage.url, passage.page), _citation(passage))
    return list(unique.values())


class ProtocolBuilder:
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

    def _product_flags(self, text: str) -> list[str]:
        """A point that names a brand or shop product from config\\products.toml is flagged for her to check."""
        lowered = text.lower()
        named = [n for n in self.settings.products() if n.lower() in lowered]
        # "Brain Calm Magnesium" also holds "Brain Calm": only the longest name is reported.
        return [f"names_product: {n}" for n in named if not any(n != m and n.lower() in m.lower() for m in named)]

    def _done_writing(self) -> None:
        """Frees the writer's memory once a protocol is written. The next question loads the chat model, which it
        would have to anyway."""
        release = getattr(self.models, "release", None)
        if release:
            release("writer")

    def write(self, topic: str, focus: str = "") -> Protocol:
        """Drafts the article offline, from whatever is on her shelves. It stays a draft until she keeps it."""
        topic, focus = " ".join(topic.split()), " ".join(focus.split())
        if not topic:
            raise NotAllowed("A protocol needs a topic.")
        subject = f"{topic} {focus}".strip()

        name = slugify(subject)
        known = self.protocols.is_saved(name) or self.protocols.is_draft(name)
        version = self.protocols.get(name).version + 1 if known else 1
        sections: list[Section] = []
        for config in self.settings.protocols.sections:  # in order, each told what the ones before it covered
            already = [split_lead(clean_claim(c.text))[0] for s in sections for c in s.claims]
            sections.append(self._write_section(subject, config, already=[a for a in already if a][-24:]))
        protocol = Protocol(
            name=name,
            title=subject.title(),
            topic=topic,
            focus=focus,
            version=version,
            summary=self._glance(sections),
            sections=sections,
            last_researched=_now(),
        )
        saved = self.protocols.save_draft(protocol)
        self._done_writing()
        return saved

    def _glance(self, sections: list[Section]) -> list[Claim]:
        """The summary at the top, written from the article's own points. Each takeaway carries the sources of the
        points it rests on, and its doses are checked against those points, which were checked against their
        passages. An article with nothing written has no summary."""
        points = [c for s in sections for c in s.claims if c.citations]
        if not points:
            return []
        listed = "\n".join(f"[{n}] {clean_claim(c.text)}" for n, c in enumerate(points, start=1))
        reply = self.models.chat(
            [
                {"role": "system", "content": self.settings.prompt("protocol_glance")},
                {"role": "user", "content": f"<points>\n{listed}\n</points>"},
            ],
            max_tokens=400,
            temperature=0.2,
            role="writer",
        )
        # The points stand in for passages, so the usual claim checks apply to the summary too.
        stand_ins = [Passage(title="", page="", section="", text=clean_claim(c.text), similarity=1.0) for c in points]
        summary = []
        for line in bullets(plain(reply))[:5]:
            numbers = cited_numbers(line, len(points))
            summary.append(
                Claim(
                    text=line,
                    citations=[cite for n in numbers for cite in points[n - 1].citations],
                    flags=check_claim(line, stand_ins) + self._product_flags(line),
                )
            )
        return summary

    def _write_section(
        self, subject: str, section: ProtocolSection, feedback: str = "", already: list[str] | None = None
    ) -> Section:
        ask = section.ask.format(topic=subject)
        passages, covered = self.library.search(ask, about=subject)
        if not covered or not passages:
            return Section(heading=section.heading, note=NOT_COVERED)
        passages = on_topic(passages, subject)

        corrections = corrections_block(self.memory.relevant(f"{subject} {section.heading} {feedback}"))
        style = f"How this section is written: {(section.style or DEFAULT_STYLE).replace('{Topic}', subject.capitalize())}"
        system = "\n\n".join(filter(None, [self.settings.prompt("protocol_section"), style, corrections]))
        disagreement = f"\n\nShe rejected the earlier version: {feedback}\nFind other approaches." if feedback else ""
        earlier = f"\n\nEarlier sections already cover: {'; '.join(already)}. Don't repeat them." if already else ""
        user = f"{passage_block(passages)}\n\nTopic: {subject}\nSection: {section.heading}{disagreement}{earlier}"
        reply = self.models.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=900,
            temperature=0.3,
            role="writer",
        )
        if "NOTHING USEFUL" in reply:
            return Section(heading=section.heading, note=NOT_COVERED)
        claims = []
        for line in bullets(plain(reply)):
            numbers = cited_numbers(line, len(passages))
            flags = check_claim(line, passages)
            if not section.dose_check:  # a lab range like "180 IU/L" isn't a dose
                flags = [f for f in flags if not f.startswith("dose_not_in_source")]
            claims.append(
                Claim(
                    text=line,
                    citations=_citations([passages[n - 1] for n in numbers]),
                    flags=flags + self._product_flags(line) + medication_flags(line),
                )
            )
        return Section(heading=section.heading, claims=claims)

    def disagree(self, name: str, feedback: str, section: str = "") -> dict:
        """Remembers her objection as a correction and marks the draft for a rewrite. Nothing is searched: `revise`
        rewrites the section from her library with the objection in front of the writer."""
        protocol = self.protocols.get(name)
        if section and section not in [s.heading for s in protocol.sections]:
            raise NotFound("That section isn't in this protocol.")
        self.memory.add(correct=feedback, topic=protocol.topic, protocol=name)

        protocol.status = "draft"
        protocol.pending_feedback = feedback
        protocol.pending_section = section
        self.protocols.save_draft(protocol)
        return {"protocol": name}

    def revise(self, name: str) -> Protocol:
        """Rewrites the disputed section, or all of them, around her objection. The old version is kept."""
        protocol = self.protocols.get(name)
        if not protocol.pending_feedback:
            raise NotAllowed("There's no disagreement waiting on this protocol.")
        subject = f"{protocol.topic} {protocol.focus}".strip()
        by_heading = {s.heading: s for s in self.settings.protocols.sections}

        rewritten = []
        for section in protocol.sections:
            target = not protocol.pending_section or section.heading == protocol.pending_section
            if target and section.heading in by_heading:
                rewritten.append(self._write_section(subject, by_heading[section.heading], protocol.pending_feedback))
            else:
                rewritten.append(section)

        protocol.sections = rewritten
        protocol.summary = self._glance(rewritten)
        protocol.version += 1
        protocol.status = "draft"
        protocol.pending_feedback = ""
        protocol.pending_section = ""
        saved = self.protocols.save_draft(protocol)
        self._done_writing()
        return saved
