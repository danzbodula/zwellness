"""A local copy of holistic websites' articles. Searching it happens entirely on this PC.

This module has no network code. Downloading lives in core\\research\\crawler.py.
"""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from momllm.config import Settings
from momllm.core.library import Passage, chunk_text
from momllm.core.sites import SiteDirectory
from momllm.core.terms import Terms, bucket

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
TITLE_WEIGHT = 5.0
CANDIDATES = 60
PER_PAGE_LIMIT = 2

class SiteIndex:
    def __init__(self, settings: Settings, sites: SiteDirectory) -> None:
        self.path = settings.site_index_path
        self.sites = sites
        self.settings = settings
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("pragma journal_mode=wal")
            db.executescript(SCHEMA)

    def knows_word(self, word: str) -> bool:
        """Whether a word appears in the downloaded articles. The index matches on word stems."""
        word = "".join(c for c in word.lower() if c.isalpha())
        if not word:
            return False
        with closing(self._connect()) as db:
            return bool(db.execute("select 1 from chunks_fts where chunks_fts match ? limit 1", (f'"{word}"',)).fetchone())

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

    def search(self, question: str, limit: int | None = None, about: str | None = None) -> tuple[list[Passage], bool]:
        """Keyword search over sites her settings allow. Nothing leaves this PC.

        `about` is a protocol's topic: pages whose title is about it come first, so a page on another condition that
        mentions the topic in passing doesn't fill the results.
        """
        limit = limit or self.settings.site_index.results
        terms = Terms(question, self.settings.terms())
        topic = Terms(about, self.settings.terms()) if about else None
        weights = self.sites.allowed_site_weights()
        if not terms.words or not weights:
            return [], False

        marks = ",".join("?" for _ in weights)
        with closing(self._connect()) as db:
            rows = db.execute(
                f"select c.id, c.text, p.title, p.url, p.site, bm25(chunks_fts, {TITLE_WEIGHT}, 1.0) as score "
                "from chunks_fts join chunks c on c.id = chunks_fts.rowid join pages p on p.id = c.page_id "
                f"where chunks_fts match ? and p.site in ({marks}) order by score limit ?",
                (terms.match(), *weights, CANDIDATES),
            ).fetchall()
            total = db.execute("select count(*) from chunks").fetchone()[0]
            terms.weigh(
                lambda q: db.execute("select count(*) from chunks_fts where chunks_fts match ?", (q,)).fetchone()[0],
                total,
            )

        ranked = []
        for row in rows:
            words = f"{row['title']} {row['text']}"
            share, subject = terms.share(words), terms.subject_share(words)
            focus = terms.subject_focus(row["title"], row["text"])
            titled = bucket(topic.share(row["title"])) if topic and topic.words else 0.0
            # bm25 is negative, and lower is better, so a heavier site weight makes it more negative.
            ranked.append((titled, focus, subject, share, row["score"] * weights[row["site"]], row))
        ranked.sort(key=lambda r: (-r[0], -bucket(r[1]), -bucket(r[2]), -bucket(r[3]), r[4]))

        passages: list[Passage] = []
        per_page: dict[str, int] = {}
        for _, focus, subject, share, _, row in ranked:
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
                    similarity=share,
                    shelf="Websites",
                    evidence=f"{self.sites.labels['cached']} · {self.sites.label(row['site'])}",
                    cached=True,
                    url=row["url"],
                    match=share,
                    subject=subject,
                    focus=focus,
                )
            )
            if len(passages) >= limit:
                break
        covered = any(p.match >= self.settings.library.coverage_min_share for p in passages)
        return passages, covered
