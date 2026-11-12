"""Builds the backend once, for the API to use."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from momllm.config import Settings
from momllm.core.answers import Answerer
from momllm.core.builder import ProtocolBuilder
from momllm.core.jobs import JobQueue
from momllm.core.labs import LabDesk
from momllm.core.chats import ChatStore
from momllm.core.library import Library
from momllm.core.llm import LocalModels, ModelClient
from momllm.core.memory import CorrectionStore
from momllm.core.errors import NotFound
from momllm.core.notes import REVIEWED_STATES, NoteStore, Status
from momllm.core.pipeline import Pipeline
from momllm.core.progress import StepLog
from momllm.core.protocols import ProtocolLibrary
from momllm.core.reviews import ReviewStore
from momllm.core.research.crawler import SiteCrawler
from momllm.core.research.desk import ResearchDesk
from momllm.core.research.http import ResearchClient
from momllm.core.research.web import WebDesk
from momllm.core.research.websearch import ModelEndpoint, WebSearch
from momllm.core.site_index import SiteIndex
from momllm.core.sites import SiteDirectory

CLIENT_NOTES_CHARS = 3000  # a client's notes in a lab reading, to keep prompts near 8K tokens


def _older_than(when: str, days: int) -> bool:
    """True when never done, or done more than this many days ago."""
    if not when:
        return True
    return datetime.fromisoformat(when) < datetime.now(UTC) - timedelta(days=days)


@dataclass
class Services:
    settings: Settings
    models: ModelClient
    store: NoteStore
    jobs: JobQueue
    pipeline: Pipeline
    library: Library
    protocols: ProtocolLibrary
    memory: CorrectionStore
    answerer: Answerer
    labs: LabDesk
    desk: ResearchDesk
    builder: ProtocolBuilder
    site_index: SiteIndex
    crawler: SiteCrawler
    chats: ChatStore
    web: WebDesk
    reviews: ReviewStore
    steps: StepLog = field(default_factory=StepLog)  # the steps of each answer being written, for the chat to show

    # ---- Clients: the name or initials she gives notes and labs, kept only in their records ----

    @staticmethod
    def _same_client(a: str, b: str) -> bool:
        return bool(a.strip()) and a.strip().casefold() == b.strip().casefold()

    def clients(self) -> list[dict]:
        """Everyone she has labeled a note or lab for, with how many of each, newest first."""
        found: dict[str, dict] = {}
        for note in self.store.list():
            if note.client.strip():
                c = found.setdefault(note.client.strip().casefold(), {"name": note.client.strip(), "notes": 0, "labs": 0, "last": ""})
                c["notes"] += 1
                c["last"] = max(c["last"], note.updated_at)
        for lab in self.labs.list():
            if lab.client.strip():
                c = found.setdefault(lab.client.strip().casefold(), {"name": lab.client.strip(), "notes": 0, "labs": 0, "last": ""})
                c["labs"] += 1
                c["last"] = max(c["last"], lab.created_at)
        return sorted(found.values(), key=lambda c: c["last"], reverse=True)

    def client(self, name: str) -> dict:
        notes = [n for n in self.store.list() if self._same_client(n.client, name)]
        labs = [r for r in self.labs.list() if self._same_client(r.client, name)]
        if not notes and not labs:
            raise NotFound("There's nothing filed under that client.")
        return {
            "name": (notes[0].client if notes else labs[0].client).strip(),
            "notes": [n.model_dump() for n in sorted(notes, key=lambda n: n.created_at, reverse=True)],
            "labs": [
                {"id": r.id, "status": r.status, "created_at": r.created_at, "context": r.context, "client": r.client}
                for r in sorted(labs, key=lambda r: r.created_at, reverse=True)
            ],
        }

    def client_notes(self, name: str) -> str:
        """Her reviewed notes for a client, newest first, so a lab reading checks herbs against the medicines in them."""
        if not name.strip():
            return ""
        notes = [n for n in self.store.list() if self._same_client(n.client, name) and n.status in REVIEWED_STATES]
        parts: list[str] = []
        for note in sorted(notes, key=lambda n: n.created_at, reverse=True):
            parts.append(self.store.read_transcription(note.id).strip())
        return "\n\n---\n\n".join(parts)[:CLIENT_NOTES_CHARS]

    def interpret_labs(self, lab_id: str):
        record = self.labs.get(lab_id)
        return self.labs.interpret(lab_id, self.client_notes(record.client))

    def status(self) -> dict:
        """Health and counts only. Nothing here may contain patient or book content."""
        notes = self.store.list()
        books = self.library.books()
        protocols = self.protocols.list()
        loaded = getattr(self.models, "loaded_model", lambda: None)()
        return {
            "environment": self.settings.env_name,
            "name": self.settings.practitioner_name,
            "real_data_allowed": self.settings.environment.hardening_passed,
            "loaded_model": loaded,
            "jobs_waiting": self.jobs.pending(),
            "notes": {s.value: sum(n.status == s for n in notes) for s in Status},
            "sources": {
                "indexed": sum(b["status"] == "indexed" for b in books),
                "failed": sum(b["status"] == "failed" for b in books),
                "needs_reindex": self.library.needs_reindex(),
            },
            "protocols": {
                "saved": len(protocols),
                "drafts": len(self.protocols.drafts()),
                "due_for_research": len(self.builder.due()),
            },
            "labs": len(self.labs.list()),
            "corrections": len(self.memory.list()),
            # The same words waiting twice are one search: sending one covers both.
            "searches_waiting": len({" ".join(p["query"].lower().split()) for p in self.desk.list("waiting")}),
            "holistic_lean": self.desk.sites.prefs().lean,
            "web_search": "ready" if self.desk.client.search_keys() else "needs a key",
            "web_engine": "ready" if self.web.engine.available() else "missing",
            "site_index": {
                "articles": (index := self.site_index.summary())["pages"],
                "last_download": index["last_crawl"],
                "downloading": self.crawler.running,
                "due": _older_than(index["last_crawl"], self.settings.protocols.refresh_days),
            },
        }

    def close(self) -> None:
        closer = getattr(self.models, "close", None)
        if closer:
            closer()


def build_services(
    settings: Settings,
    models: ModelClient | None = None,
    research_client: ResearchClient | None = None,
    web_engine: WebSearch | None = None,
) -> Services:
    models = models or LocalModels(settings)
    client = research_client or ResearchClient(settings, SiteDirectory(settings))
    store = NoteStore(settings.notes_dir)
    jobs = JobQueue()
    pipeline = Pipeline(settings, store, models, jobs)
    site_index = SiteIndex(settings, client.sites)
    library = Library(settings, models, site_index)
    protocols = ProtocolLibrary(settings.protocols_dir, settings.chat_drafts_dir)
    memory = CorrectionStore(settings.memory_path, settings.terms())
    answerer = Answerer(settings, library, protocols, memory, models)
    labs = LabDesk(settings, library, protocols, memory, models)
    desk = ResearchDesk(settings, library, client)
    builder = ProtocolBuilder(settings, library, protocols, memory, models, desk)
    crawler = SiteCrawler(settings, client, site_index)
    chats = ChatStore(settings.chats_path)
    web = WebDesk(
        settings,
        web_engine or WebSearch(settings.websearch, keys=client.search_keys, log_path=settings.research_log),
        client.sites, library, models,
        *_engine_model(models), jobs=jobs, site_index=site_index,
    )  # fmt: skip
    return Services(
        settings, models, store, jobs, pipeline, library, protocols, memory, answerer, labs, desk, builder,
        site_index, crawler, chats, web, ReviewStore(settings.data_root / "index" / "reviews"),
    )  # fmt: skip


def _engine_model(models: ModelClient) -> tuple:
    """The web-search engine uses the writer model, Qwen3.5 9B, on the app's own llama-server."""
    opener = getattr(models, "open_endpoint", None)
    if opener is None:
        return None, None

    def endpoint() -> ModelEndpoint:
        return ModelEndpoint(*opener("writer"))

    return endpoint, lambda: models.release("writer")
