"""A local copy of holistic websites' articles. Searching it happens entirely on this PC.

This module has no network code. Downloading lives in core\\research\\crawler.py.
"""

import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from momllm.config import Settings
from momllm.core.library import Passage, chunk_text
from momllm.core.sites import SiteDirectory

SCHEMA = """
create table if not exists pages (
    id integer primary key,
    site text not null,
    url text not null unique,
    title text not null,
    published text not null default '',
    modified text not null default '',
    text text not null
);
create table if not exists chunks (
    id integer primary key,
    page_id integer not null,
    text text not null
);
create index if not exists chunks_by_page on chunks(page_id);
create virtual table if not exists chunks_fts using fts5(
    title, text, content='', contentless_delete=1, tokenize='porter unicode61'
);
create table if not exists crawls (
    site text primary key,
    newest_modified text not null default '',
    crawled_at text not null default '',
    pages integer not null default 0,
    status text not null default ''
);
"""
STOP = set(
    """a about after all also an and any are as at be been being but by can could did do does for from had has have
    how i if in into is it its may might more most my no not of on or our should so some such than that the their
    them then there these they this those to too use used using very was we were what when where which while who
    why will with would you your help helps work works watch""".split()
)
TITLE_WEIGHT = 5.0
CANDIDATES = 60
PER_PAGE_LIMIT = 2
COVERAGE_SHARE = 0.6


def query_terms(question: str) -> list[str]:
    seen: list[str] = []
    for word in re.findall(r"\w+", question.lower()):
        if len(word) > 2 and word not in STOP and word not in seen:
            seen.append(word)
    return seen


def _stem(word: str) -> str:
    """A rough stem, only for counting which question words a passage contains."""
    return re.sub(r"(ing|ies|es|s|ed)$", "", word)[:7]


class SiteIndex:
    def __init__(self, settings: Settings, sites: SiteDirectory) -> None:
        self.path = settings.site_index_path
        self.sites = sites
        self.settings = settings
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("pragma journal_mode=wal")
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=60)
        db.row_factory = sqlite3.Row
        return db

    def upsert(self, site: str, url: str, title: str, published: str, modified: str, text: str) -> None:
        """Adds or replaces one article. A changed article's old chunks are removed first."""
        with closing(self._connect()) as db, db:
            old = db.execute("select id from pages where url = ?", (url,)).fetchone()
            if old:
                for chunk in db.execute("select id from chunks where page_id = ?", (old["id"],)).fetchall():
                    db.execute("delete from chunks_fts where rowid = ?", (chunk["id"],))
                db.execute("delete from chunks where page_id = ?", (old["id"],))
                db.execute("delete from pages where id = ?", (old["id"],))
            page_id = db.execute(
                "insert into pages (site, url, title, published, modified, text) values (?, ?, ?, ?, ?, ?)",
                (site, url, title, published, modified, text),
            ).lastrowid
            for piece in chunk_text(text, self.settings.library.chunk_chars):
                chunk_id = db.execute("insert into chunks (page_id, text) values (?, ?)", (page_id, piece)).lastrowid
                db.execute("insert into chunks_fts (rowid, title, text) values (?, ?, ?)", (chunk_id, title, piece))

    def state(self, site: str) -> dict:
        with closing(self._connect()) as db:
            row = db.execute("select * from crawls where site = ?", (site,)).fetchone()
        return dict(row) if row else {"site": site, "newest_modified": "", "crawled_at": "", "pages": 0, "status": ""}

    def finish(self, site: str, newest_modified: str, status: str) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with closing(self._connect()) as db, db:
            pages = db.execute("select count(*) from pages where site = ?", (site,)).fetchone()[0]
            db.execute(
                "insert into crawls (site, newest_modified, crawled_at, pages, status) values (?, ?, ?, ?, ?) "
                "on conflict(site) do update set newest_modified = excluded.newest_modified, "
                "crawled_at = excluded.crawled_at, pages = excluded.pages, status = excluded.status",
                (site, newest_modified, now, pages, status),
            )

    def summary(self) -> dict:
        with closing(self._connect()) as db:
            pages = db.execute("select count(*) from pages").fetchone()[0]
            sites = [dict(r) for r in db.execute("select * from crawls order by site")]
        last = max((s["crawled_at"] for s in sites), default="")
        return {"pages": pages, "last_crawl": last, "sites": sites}

    def search(self, question: str, limit: int | None = None) -> tuple[list[Passage], bool]:
        """Keyword search over sites her settings allow. Nothing leaves this PC."""
        limit = limit or self.settings.site_index.results
        terms = query_terms(question)
        weights = self.sites.allowed_site_weights()
        if not terms or not weights:
            return [], False

        match = " OR ".join(f'"{t}"' for t in terms)
        marks = ",".join("?" for _ in weights)
        with closing(self._connect()) as db:
            rows = db.execute(
                f"select c.id, c.text, p.title, p.url, p.site, bm25(chunks_fts, {TITLE_WEIGHT}, 1.0) as score "
                "from chunks_fts join chunks c on c.id = chunks_fts.rowid join pages p on p.id = c.page_id "
                f"where chunks_fts match ? and p.site in ({marks}) order by score limit ?",
                (match, *weights, CANDIDATES),
            ).fetchall()

        stems = [_stem(t) for t in terms]
        needed = max(2, round(COVERAGE_SHARE * len(stems))) if len(stems) > 1 else 1
        ranked = []
        for row in rows:
            haystack = f"{row['title']} {row['text']}".lower()
            hits = sum(1 for s in stems if s in haystack)
            # bm25 is negative, and lower is better, so a heavier site weight makes it more negative.
            ranked.append((hits, row["score"] * weights[row["site"]], row))
        ranked.sort(key=lambda r: (-r[0], r[1]))

        passages: list[Passage] = []
        per_page: dict[str, int] = {}
        for hits, _, row in ranked:
            if per_page.get(row["url"], 0) >= PER_PAGE_LIMIT:
                continue
            per_page[row["url"]] = per_page.get(row["url"], 0) + 1
            name = self.sites.site_name(row["site"])
            passages.append(
                Passage(
                    title=f"{row['title']} ({name})",
                    page="",
                    section=row["title"],
                    text=row["text"],
                    similarity=hits / len(stems),
                    shelf="Websites",
                    evidence=self.sites.label(row["site"]),
                    url=row["url"],
                )
            )
            if len(passages) >= limit:
                break
        covered = bool(ranked) and ranked[0][0] >= needed
        return passages, covered
