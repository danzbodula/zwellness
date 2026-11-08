"""Builds protocols from approved research. It holds no patient data, so it may use the research desk."""

import json
import secrets
from datetime import UTC, datetime

from momllm.config import ProtocolSection, Settings
from momllm.core.answers import plain
from momllm.core.claims import bullets, check_claim, cited_numbers
from momllm.core.errors import AppError, NotAllowed, NotFound
from momllm.core.library import Library, Passage
from momllm.core.llm import ModelClient
from momllm.core.memory import CorrectionStore, corrections_block
from momllm.core.protocols import (
    Citation,
    Claim,
    Protocol,
    ProtocolLibrary,
    Section,
    claim_changes,
    slugify,
)
from momllm.core.research.desk import ResearchDesk
from momllm.core.tools import passage_block

NOT_COVERED = "The approved research didn't cover this section."


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _citation(passage: Passage) -> Citation:
    return Citation(
        title=passage.title, url=passage.url, page=passage.page, section=passage.section, evidence=passage.evidence
    )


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
        desk: ResearchDesk,
    ) -> None:
        self.settings = settings
        self.library = library
        self.protocols = protocols
        self.memory = memory
        self.models = models
        self.desk = desk
        self.builds = settings.protocols_dir / ".builds"
        self.builds.mkdir(parents=True, exist_ok=True)

    def _live_sources(self) -> list[str]:
        """Skips the live holistic-site search when the local copy has articles, since writing reads it anyway."""
        active = self.desk.sites.active_sources()
        index = self.library.site_index
        if index is not None and index.summary()["pages"] and len(active) > 1:
            active = [s for s in active if s != "holistic_sites"]
        return active

    def plan(self, topic: str, focus: str = "") -> dict:
        """Proposes the searches for a topic. Nothing runs until each one is approved."""
        build_id = f"b-{secrets.token_hex(6)}"
        subject = f"{topic} {focus}".strip()
        sources = self._live_sources()
        proposals = [
            self.desk.propose(template.format(topic=subject), sources, build_id=build_id)
            for template in self.settings.protocols.searches
        ]
        self._save_build(build_id, {"kind": "protocol", "topic": topic, "focus": focus})
        return {"build_id": build_id, "proposals": proposals}

    def _build(self, build_id: str) -> dict:
        path = self.builds / f"{build_id}.json"
        if not path.exists():
            raise NotFound("That protocol build doesn't exist.")
        return json.loads(path.read_text(encoding="utf-8"))

    def _save_build(self, build_id: str, data: dict) -> None:
        data = {"created_at": _now(), "finished": False} | data
        (self.builds / f"{build_id}.json").write_text(json.dumps(data), encoding="utf-8")

    def _finish_build(self, build_id: str) -> None:
        self._save_build(build_id, self._build(build_id) | {"finished": True})

    def open_builds(self) -> list[dict]:
        """Builds she started but didn't finish, such as searches sent and the sheet closed before writing.

        Builds made before builds recorded their kind are left out, since there's no telling if they finished.
        """
        found = []
        for path in sorted(self.builds.glob("b-*.json")):
            build = json.loads(path.read_text(encoding="utf-8"))
            if "kind" not in build or build.get("finished"):
                continue
            proposals = self.desk.list(build_id=path.stem)
            name = build.get("refresh") or build.get("disagree")
            subject = f"{build.get('topic', '')} {build.get('focus', '')}".strip()
            found.append({
                "build_id": path.stem,
                "kind": build["kind"],
                "protocol": name,
                "title": self.protocols.get(name).title if name and self._exists(name) else subject.title(),
                "waiting": sum(p["status"] == "waiting" for p in proposals),
                "done": sum(p["status"] == "done" for p in proposals),
                "created_at": build["created_at"],
            })
        return found

    def set_aside(self, build_id: str) -> None:
        """Her "not now" for an unfinished build: its unsent searches are dismissed and nothing is written."""
        for proposal in self.desk.list("waiting", build_id):
            self.desk.dismiss(proposal["id"])
        self._finish_build(build_id)

    def _exists(self, name: str) -> bool:
        return self.protocols.is_saved(name) or self.protocols.is_draft(name)

    def write(self, build_id: str) -> Protocol:
        """Drafts the article offline, from whatever is on the shelves after approved research."""
        build = self._build(build_id)
        topic, focus = build["topic"], build["focus"]
        subject = f"{topic} {focus}".strip()

        name = slugify(subject)
        known = self.protocols.is_saved(name) or self.protocols.is_draft(name)
        version = self.protocols.get(name).version + 1 if known else 1
        sections = [self._write_section(subject, s) for s in self.settings.protocols.sections]
        protocol = Protocol(
            name=name,
            title=f"{subject.title()}: Functional Protocol",
            topic=topic,
            focus=focus,
            version=version,
            sections=sections,
            searches=[p["query"] for p in self.desk.list("done", build_id)],
            last_researched=_now(),
        )
        saved = self.protocols.save_draft(protocol)
        self._finish_build(build_id)
        return saved

    def due(self) -> list[Protocol]:
        return self.protocols.due(self.settings.protocols.refresh_days)

    def plan_refresh(self, name: str) -> dict:
        """Proposes the same searches again. She still approves each one."""
        protocol = self.protocols.get(name)
        if not self.protocols.is_saved(name):
            raise NotAllowed("Only saved protocols are re-researched.")
        build_id = f"b-{secrets.token_hex(6)}"
        searches = protocol.searches or [protocol.topic]
        sources = self._live_sources()
        proposals = [self.desk.propose(query, sources, build_id=build_id) for query in searches]
        self._save_build(build_id, {"kind": "refresh", "refresh": name, "after_source": self.library.latest_id()})
        return {"build_id": build_id, "proposals": proposals}

    def finish_refresh(self, build_id: str) -> dict:
        """Compares against what's new. An updated draft is made only if something new came back."""
        build = self._build(build_id)
        name = build.get("refresh")
        if not name:
            raise NotAllowed("That build isn't a refresh.")
        saved = self.protocols.get(name)
        new_sources = self.library.added_after(build["after_source"])
        when = _now()
        if not new_sources:
            self.protocols.mark_researched(name, when)
            self._finish_build(build_id)
            return {"protocol": name, "new_sources": 0, "changes": [], "draft": False}

        subject = f"{saved.topic} {saved.focus}".strip()
        draft = saved.model_copy(deep=True)
        draft.sections = [self._write_section(subject, s) for s in self.settings.protocols.sections]
        draft.version += 1
        draft.status = "draft"
        draft.last_researched = when
        draft.changes = claim_changes(saved, draft)
        self.protocols.save_draft(draft)
        self._finish_build(build_id)
        return {"protocol": name, "new_sources": len(new_sources), "changes": draft.changes, "draft": True}

    def _write_section(self, subject: str, section: ProtocolSection, feedback: str = "") -> Section:
        ask = section.ask.format(topic=subject)
        passages, covered = self.library.search(ask, about=subject)
        if not covered or not passages:
            return Section(heading=section.heading, note=NOT_COVERED)

        corrections = corrections_block(self.memory.relevant(f"{subject} {section.heading} {feedback}"))
        system = "\n\n".join(filter(None, [self.settings.prompt("protocol_section"), corrections]))
        disagreement = f"\n\nShe rejected the earlier version: {feedback}\nFind other approaches." if feedback else ""
        user = f"{passage_block(passages)}\n\nTopic: {subject}\nSection: {section.heading}{disagreement}"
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
            claims.append(
                Claim(
                    text=line,
                    citations=_citations([passages[n - 1] for n in numbers]),
                    flags=check_claim(line, passages),
                )
            )
        return Section(heading=section.heading, claims=claims)

    def disagree(self, name: str, feedback: str, section: str = "") -> dict:
        """Remembers her objection and proposes alternative searches. The draft isn't finished until she says so."""
        protocol = self.protocols.get(name)
        if section and section not in [s.heading for s in protocol.sections]:
            raise NotFound("That section isn't in this protocol.")
        self.memory.add(correct=feedback, topic=protocol.topic, protocol=name)

        protocol.status = "draft"
        protocol.pending_feedback = feedback
        protocol.pending_section = section
        self.protocols.save_draft(protocol)

        build_id = f"b-{secrets.token_hex(6)}"
        proposals = []
        sources = self._live_sources()
        for query in self._alternative_searches(protocol, feedback):
            try:
                proposals.append(self.desk.propose(query, sources, build_id=build_id))
            except AppError:
                continue  # the gate refused it, so it's never shown or sent
        self._save_build(build_id, {"kind": "disagree", "disagree": name, "topic": protocol.topic})
        return {"protocol": name, "build_id": build_id, "proposals": proposals}

    def _alternative_searches(self, protocol: Protocol, feedback: str) -> list[str]:
        schema = {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3}
        messages = [
            {"role": "system", "content": self.settings.prompt("alternatives")},
            {"role": "user", "content": f"Topic: {protocol.topic}\nHer objection: {feedback}"},
        ]
        reply = self.models.chat(messages, max_tokens=120, temperature=0.2, schema=schema)
        try:
            return [q for q in json.loads(reply) if isinstance(q, str)]
        except ValueError:
            return []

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
        protocol.version += 1
        protocol.status = "draft"
        protocol.pending_feedback = ""
        protocol.pending_section = ""
        saved = self.protocols.save_draft(protocol)
        for build in self.open_builds():
            if build["kind"] == "disagree" and build["protocol"] == name:
                self._finish_build(build["build_id"])
        return saved
