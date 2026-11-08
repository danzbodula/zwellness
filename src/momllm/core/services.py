"""Builds the backend once, for the API to use."""

from dataclasses import dataclass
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
from momllm.core.notes import NoteStore, Status
from momllm.core.pipeline import Pipeline
from momllm.core.protocols import ProtocolLibrary
from momllm.core.research.crawler import SiteCrawler
from momllm.core.research.desk import ResearchDesk
from momllm.core.research.http import ResearchClient
from momllm.core.site_index import SiteIndex
from momllm.core.sites import SiteDirectory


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

    def status(self) -> dict:
        """Health and counts only. Nothing here may contain patient or book content."""
        notes = self.store.list()
        books = self.library.books()
        protocols = self.protocols.list()
        loaded = getattr(self.models, "loaded_model", lambda: None)()
        return {
            "environment": self.settings.env_name,
            "real_data_allowed": self.settings.environment.hardening_passed,
            "loaded_model": loaded,
            "jobs_waiting": self.jobs.pending(),
            "notes": {s.value: sum(n.status == s for n in notes) for s in Status},
            "sources": {
                "indexed": sum(b["status"] == "indexed" for b in books),
                "failed": sum(b["status"] == "failed" for b in books),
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
    settings: Settings, models: ModelClient | None = None, research_client: ResearchClient | None = None
) -> Services:
    models = models or LocalModels(settings)
    client = research_client or ResearchClient(settings, SiteDirectory(settings))
    store = NoteStore(settings.notes_dir)
    jobs = JobQueue()
    pipeline = Pipeline(settings, store, models, jobs)
    site_index = SiteIndex(settings, client.sites)
    library = Library(settings, models, site_index)
    protocols = ProtocolLibrary(settings.protocols_dir)
    memory = CorrectionStore(settings.memory_path)
    answerer = Answerer(settings, library, protocols, memory, models)
    labs = LabDesk(settings, library, protocols, memory, models)
    desk = ResearchDesk(settings, library, client)
    builder = ProtocolBuilder(settings, library, protocols, memory, models, desk)
    crawler = SiteCrawler(settings, client, site_index)
    chats = ChatStore(settings.chats_path)
    return Services(
        settings, models, store, jobs, pipeline, library, protocols, memory, answerer, labs, desk, builder,
        site_index, crawler, chats,
    )  # fmt: skip
