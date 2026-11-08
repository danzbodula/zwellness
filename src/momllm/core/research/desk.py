"""Proposals: nothing leaves until she has approved the exact words."""

from __future__ import annotations

import json
import logging
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta

from momllm.config import Settings
from momllm.core.errors import AppError, NotAllowed, NotFound
from momllm.core.library import Library
from momllm.core.research.connectors import CONNECTORS
from momllm.core.research.gate import check_query
from momllm.core.research.http import ResearchClient
from momllm.core.sites import SiteDirectory

log = logging.getLogger("momllm")

SCHEMA = """
create table if not exists proposals (
    id text primary key,
    query text not null,
    sources text not null,
    build_id text,
    status text not null,
    created_at text not null,
    results text
);
"""
# Words sent within this many days aren't sent again; the earlier results are used. Monthly fresh research is
# always further apart than this, so it still sends.
REUSE_DAYS = 7


def _same(a: str, b: str) -> bool:
    return " ".join(a.lower().split()) == " ".join(b.lower().split())


class ResearchDesk:
    def __init__(self, settings: Settings, library: Library, client: ResearchClient | None = None) -> None:
        self.settings = settings
        self.library = library
        self.client = client or ResearchClient(settings, SiteDirectory(settings))
        self.sites = self.client.sites
        self.sources = settings.sources()
        settings.research_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(SCHEMA)
            columns = {r["name"] for r in db.execute("pragma table_info(proposals)")}
            if "reused_from" not in columns:
                db.execute("alter table proposals add column reused_from text")
                db.commit()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.settings.research_path)
        db.row_factory = sqlite3.Row
        return db

    def usable_sources(self) -> list[str]:
        """The sources her settings switch on, less the general web search until she has given it a key."""
        active = self.sites.active_sources()
        if not self.client.search_keys():
            active = [s for s in active if s != "web"]
        return active

    def propose(
        self, query: str, sources: list[str] | None = None, build_id: str | None = None, fresh: bool = False
    ) -> dict:
        """Checks a query and holds it. Proposing sends nothing anywhere.

        Words sent this week reuse what came back, unless `fresh`, as when she asks for fresh research.
        """
        cleaned = check_query(query, self.settings.research.max_query_words)
        active = self.sites.active_sources()
        chosen = sources or self.usable_sources()
        unknown = [s for s in chosen if s not in CONNECTORS or s not in self.sources]
        if unknown:
            raise NotAllowed(f"Unknown source: {', '.join(unknown)}.")
        off = [s for s in chosen if s not in active]
        if off:
            raise NotAllowed(f"These sources are switched off in your settings: {', '.join(off)}.")
        if not chosen:
            raise NotAllowed("Every source is switched off in your settings.")
        if build_id is None:
            # The same words already waiting for her OK are shown once, not twice.
            for waiting in self.list("waiting"):
                if waiting["build_id"] is None and _same(waiting["query"], cleaned) and set(waiting["sources"]) == set(chosen):
                    return waiting
        proposal_id = f"q-{secrets.token_hex(6)}"
        now = datetime.now(UTC).isoformat(timespec="seconds")
        week = (datetime.now(UTC) - timedelta(days=REUSE_DAYS)).isoformat(timespec="seconds")
        recent = None if fresh else self._sent_since(cleaned, week)
        with closing(self._connect()) as db, db:
            if recent:
                # Sent this week already: what came back is on the shelves, so nothing is sent again.
                db.execute(
                    "insert into proposals (id, query, sources, build_id, status, created_at, results, reused_from) "
                    "values (?, ?, ?, ?, 'reused', ?, ?, ?)",
                    (proposal_id, cleaned, json.dumps(chosen), build_id, now, json.dumps(recent["results"]), recent["id"]),
                )
            else:
                db.execute(
                    "insert into proposals (id, query, sources, build_id, status, created_at) values (?, ?, ?, ?, 'waiting', ?)",
                    (proposal_id, cleaned, json.dumps(chosen), build_id, now),
                )
        return self.get(proposal_id)

    def _sent_since(self, query: str, since: str) -> dict | None:
        sent = [p for p in self.list("done") if _same(p["query"], query) and p["created_at"] >= since]
        return sent[-1] if sent else None

    def _twins(self, proposal: dict) -> list[dict]:
        """Other searches waiting for her OK with the same words, such as one from a protocol and one of her own."""
        return [p for p in self.list("waiting") if p["id"] != proposal["id"] and _same(p["query"], proposal["query"])]

    def get(self, proposal_id: str) -> dict:
        with closing(self._connect()) as db:
            row = db.execute("select * from proposals where id = ?", (proposal_id,)).fetchone()
        if row is None:
            raise NotFound("That search proposal doesn't exist.")
        return self._public(row)

    def list(self, status: str | None = None, build_id: str | None = None) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("select * from proposals order by created_at").fetchall()
        items = [self._public(r) for r in rows]
        return [
            p
            for p in items
            if (status is None or p["status"] == status) and (build_id is None or p["build_id"] == build_id)
        ]

    @staticmethod
    def _public(row: sqlite3.Row) -> dict:
        data = dict(row)
        data["sources"] = json.loads(data["sources"])
        data["results"] = json.loads(data["results"]) if data["results"] else None
        return data

    def claim(self, proposal_id: str) -> dict:
        """Marks a proposal approved, once. Approval is per query, and can't be replayed."""
        proposal = self.get(proposal_id)
        if proposal["status"] != "waiting":
            raise NotAllowed("That search has already been handled.")
        with closing(self._connect()) as db, db:
            db.execute("update proposals set status = 'approved' where id = ?", (proposal_id,))
        return self.get(proposal_id)

    def dismiss(self, proposal_id: str) -> dict:
        """Her "Don't send". The search is kept, marked dismissed, so the record shows it was never sent."""
        proposal = self.get(proposal_id)
        if proposal["status"] != "waiting":
            raise NotAllowed("That search has already been handled.")
        with closing(self._connect()) as db, db:
            for p in [proposal, *self._twins(proposal)]:  # her "Don't send" is about the words, wherever they wait
                db.execute("update proposals set status = 'dismissed' where id = ?", (p["id"],))
        return self.get(proposal_id)

    def run(self, proposal_id: str) -> dict:
        """Runs one approved query, shelves what comes back, and logs what went out."""
        proposal = self.get(proposal_id)
        if proposal["status"] != "approved":
            raise NotAllowed("That search hasn't been approved.")

        # The gate runs again here, so a changed record can't slip through.
        query = check_query(proposal["query"], self.settings.research.max_query_words)
        limit = self.settings.research.results_per_source
        active = self.sites.active_sources()

        def fetch(name: str) -> tuple[str, object]:
            if name not in active:  # she switched it off after approving
                return "unavailable", "Switched off in your settings."
            try:
                return "ok", CONNECTORS[name](self.client, query, limit)
            except AppError as e:
                return "unavailable", e.message
            except (ValueError, KeyError, StopIteration):
                return "unavailable", "The reply couldn't be read."

        # Sources are asked at the same time. Shelving stays one at a time, because it uses the embedder.
        names = proposal["sources"]
        with ThreadPoolExecutor(max(1, len(names))) as pool:
            fetched = dict(zip(names, pool.map(fetch, names)))

        results: dict[str, dict] = {}
        for name in names:
            status, payload = fetched[name]
            if status != "ok":
                results[name] = {"status": "unavailable", "reason": payload, "titles": []}
                continue
            for finding in payload:
                self.library.add_finding(finding, self.sources[name])
            results[name] = {
                "status": "ok",
                "titles": [f"{f.title} ({f.site})" if f.site else f.title for f in payload],
            }

        self._log(query, results)
        twins = self._twins(proposal)
        with closing(self._connect()) as db, db:
            db.execute(
                "update proposals set status = 'done', results = ? where id = ?",
                (json.dumps(results), proposal_id),
            )
            # The same words waiting elsewhere share this one send. Nothing more goes out.
            for twin in twins:
                db.execute(
                    "update proposals set status = 'reused', results = ?, reused_from = ? where id = ?",
                    (json.dumps(results), proposal_id, twin["id"]),
                )
        return self.get(proposal_id)

    def _log(self, query: str, results: dict) -> None:
        self.settings.logs_dir.mkdir(parents=True, exist_ok=True)
        counts = {name: len(r["titles"]) for name, r in results.items()}
        line = json.dumps({"at": datetime.now(UTC).isoformat(timespec="seconds"), "query": query, "found": counts})
        with self.settings.research_log.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
