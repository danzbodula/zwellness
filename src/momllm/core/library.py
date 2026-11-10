"""Her books: parsing, chunking, the index, and hybrid search."""

import hashlib
import logging
import re
import shutil
import sqlite3
import zipfile
from contextlib import closing
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

import pypdfium2 as pdfium
import sqlite_vec

from momllm.config import Settings
from momllm.core.errors import AppError, NotFound
from momllm.core.llm import ModelClient
from momllm.core.terms import STOP, Terms, bucket
from momllm.core.uploads import MB, save_named

BOOK_UPLOAD_LIMIT = 150 * MB

log = logging.getLogger("momllm")

RRF_K = 60
# Among passages that hold as much of the question's subject, her books come first, then her other shelves, then
# site articles. Framing words ("actions", "energetics") only decide within those.
SHELF_RANK = {"Books": 2, "Websites": 0}
OTHER_SHELF_RANK = 1
PER_SECTION = 3  # passages from one entry of a book, or one page, so a single long section can't fill every slot
MIN_AUTHOR_WORD = 4  # an author's name word shorter than this is too common to pick a book by
INDEX_VERSION = 1  # 1: each passage is embedded with its section heading

SCHEMA = """
create table if not exists books (
    id integer primary key,
    file text not null,
    title text not null,
    format text not null,
    sha256 text not null unique,
    pages integer not null default 0,
    chunks integer not null default 0,
    status text not null,
    error text,
    shelf text not null default 'Books',
    source text not null default '',
    evidence text not null default '',
    url text not null default '',
    author text not null default ''
);
create table if not exists chunks (
    id integer primary key,
    book_id integer not null references books(id),
    page_index integer not null,
    page_label text not null,
    section text not null,
    text text not null
);
create virtual table if not exists chunks_fts using fts5(section, text, content='chunks', content_rowid='id');
"""


@dataclass
class Page:
    index: int
    label: str
    section: str
    text: str


@dataclass
class Passage:
    title: str
    page: str
    section: str
    text: str
    similarity: float
    shelf: str = "Books"
    evidence: str = ""
    url: str = ""
    match: float = 0.0  # the share of the question's weighted words this passage holds
    subject: float = 0.0  # the same, counting only the question's subject words, not its framing words
    focus: float = 1.0  # how much of the subject the passage is really about, not just mentions once
    by_author: bool = False  # from a book whose author the question names
    cached: bool = False  # a downloaded site article: a cached web page, not something she chose for her library


def shelf_rank(passage: Passage) -> int:
    return SHELF_RANK.get(passage.shelf, OTHER_SHELF_RANK)


SHELVES = [
    "Books", "Supplements", "Conditions", "Protocols", "Safety and Interactions", "Labs and Biomarkers", "Websites",
]  # fmt: skip


class BookError(AppError):
    """A book couldn't be read. The message is safe to show and to store."""


def parse_pdf(path: Path) -> tuple[str, list[Page]]:
    try:
        document = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as e:
        raise BookError("This PDF can't be opened. It may be damaged or password protected.") from e
    with closing(document):
        title = (document.get_metadata_value("Title") or "").strip() or path.stem
        pages = []
        for index in range(len(document)):
            page = document[index]
            textpage = page.get_textpage()
            text = textpage.get_text_bounded()
            textpage.close()
            page.close()
            # Cite the printed page number where the PDF has one.
            label = document.get_page_label(index) or str(index + 1)
            pages.append(Page(index=index + 1, label=label, section="", text=text))
    return title, pages


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "head"}
    BLOCKS = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "tr", "section"}
    HEADINGS = {"h1", "h2", "h3"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.heading = ""  # the first heading: a saved page's title
        # The text under each heading, so an old herbal's entries are cited by their own names, not by the first
        # heading in that part of the book.
        self.segments: list[list] = [["", []]]
        self._skipping = 0
        self._in_heading = False
        self._first = True

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self.SKIP:
            self._skipping += 1
        if tag in self.HEADINGS and not self._skipping:
            self._in_heading = True
            self.segments.append(["", []])

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skipping:
            self._skipping -= 1
        if tag in self.BLOCKS:
            self.parts.append("\n\n")
            self.segments[-1][1].append("\n\n")
        if tag in self.HEADINGS and self._in_heading:
            self._in_heading = False
            self._first = False

    def handle_data(self, data: str) -> None:
        if self._skipping:
            return
        self.parts.append(data)
        self.segments[-1][1].append(data)
        if self._in_heading:
            self.segments[-1][0] += data
            if self._first:
                self.heading += data

    def sections(self) -> list[tuple[str, str]]:
        """(heading, text) for each part of the file that holds text."""
        found = []
        for heading, parts in self.segments:
            text, heading = "".join(parts), " ".join(heading.split())
            if " ".join(text.split()) not in {"", heading}:  # a heading with nothing under it isn't a passage
                found.append((heading, text))
        return found


def parse_epub(path: Path) -> tuple[str, list[Page]]:
    """EPUBs have no fixed pages, so each spine item is cited by its section."""
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise BookError("This EPUB can't be opened. It may be damaged.") from e
    with archive:
        try:
            container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
            rootfile = next(e for e in container.iter() if e.tag.endswith("rootfile"))
            opf_path = PurePosixPath(rootfile.attrib["full-path"])
            opf = ElementTree.fromstring(archive.read(str(opf_path)))
        except (KeyError, StopIteration, ElementTree.ParseError) as e:
            raise BookError("This EPUB's structure can't be read.") from e

        title = next((e.text for e in opf.iter() if e.tag.endswith("}title") and e.text), path.stem)
        manifest = {e.attrib["id"]: e.attrib["href"] for e in opf.iter() if e.tag.endswith("}item")}
        spine = [e.attrib["idref"] for e in opf.iter() if e.tag.endswith("}itemref")]

        pages = []
        for index, item_id in enumerate(spine, start=1):
            href = manifest.get(item_id)
            if href is None:
                continue
            member = str(opf_path.parent / href)
            if member not in archive.namelist():
                continue
            extractor = _TextExtractor()
            extractor.feed(archive.read(member).decode("utf-8", errors="ignore"))
            # One page per heading: chunks never cross a page, so each passage is cited by its own entry.
            for heading, text in extractor.sections():
                pages.append(Page(index=index, label="", section=heading or f"Part {index}", text=text))
    return title.strip(), pages


def parse_page(path: Path) -> tuple[str, list[Page]]:
    """A saved web page or text file. Saved pages are cited by their title."""
    raw = path.read_text(encoding="utf-8", errors="ignore")
    if path.suffix.lower() in {".html", ".htm"}:
        extractor = _TextExtractor()
        extractor.feed(raw)
        title, text = " ".join(extractor.heading.split()) or path.stem, "".join(extractor.parts)
    else:
        title, text = path.stem, raw
    return title, [Page(index=1, label="", section=title, text=text)]


def read_author(path: Path) -> str:
    """A book's author from its own metadata, or "" when the file names none. Only PDFs and EPUBs carry one."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            with closing(pdfium.PdfDocument(path)) as document:
                return " ".join((document.get_metadata_value("Author") or "").split())
        if suffix == ".epub":
            with zipfile.ZipFile(path) as archive:
                container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
                rootfile = next(e for e in container.iter() if e.tag.endswith("rootfile"))
                opf = ElementTree.fromstring(archive.read(rootfile.attrib["full-path"]))
                return " ".join(next((e.text for e in opf.iter() if e.tag.endswith("}creator") and e.text), "").split())
    except (pdfium.PdfiumError, zipfile.BadZipFile, KeyError, StopIteration, ElementTree.ParseError, OSError):
        pass
    return ""


def embed_text(section: str, text: str) -> str:
    """What is embedded for a passage: its heading, then its words. An old herbal names the plant in the heading and
    says "it" underneath."""
    return f"{section}\n{text}" if section else text


def parse_file(path: Path) -> tuple[str, list[Page]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return parse_pdf(path)
    if suffix == ".epub":
        return parse_epub(path)
    return parse_page(path)


def chunk_text(text: str, size: int) -> list[str]:
    """Splits text at paragraph, then sentence, boundaries. Chunks never cross a page."""
    paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text)]
    pieces: list[str] = []
    for paragraph in filter(None, paragraphs):
        if len(paragraph) <= size:
            pieces.append(paragraph)
        else:
            pieces.extend(re.split(r"(?<=[.!?])\s+", paragraph))

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        while len(piece) > size:
            chunks.extend(filter(None, [current]))
            current = ""
            chunks.append(piece[:size])
            piece = piece[size:]
        if current and len(current) + len(piece) + 1 > size:
            chunks.append(current)
            current = ""
        current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks


class Library:
    def __init__(self, settings: Settings, models: ModelClient, site_index=None) -> None:
        self.settings = settings
        self.config = settings.library
        self.models = models
        self.site_index = site_index  # the local copy of holistic sites, searched on this PC
        settings.books_dir.mkdir(parents=True, exist_ok=True)
        settings.index_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(SCHEMA)
            db.execute(
                "create virtual table if not exists vec_chunks using vec0("
                f"chunk_id integer primary key, embedding float[{self.config.embedding_dimensions}] "
                "distance_metric=cosine)"
            )
            self._bring_up_to_date(db)
            db.commit()

    @staticmethod
    def _bring_up_to_date(db: sqlite3.Connection) -> None:
        """An index built by an earlier version gains what this one needs. Keywords are rebuilt here, at once; the
        embeddings and authors wait for `reindex`, which takes minutes on a full library."""
        if "author" not in {r["name"] for r in db.execute("pragma table_info(books)")}:
            db.execute("alter table books add column author text not null default ''")
        if "section" not in {r["name"] for r in db.execute("pragma table_info(chunks_fts)")}:
            db.execute("drop table chunks_fts")
            db.execute("create virtual table chunks_fts using fts5(section, text, content='chunks', content_rowid='id')")
            db.execute("insert into chunks_fts(chunks_fts) values('rebuild')")
        if not db.execute("select 1 from chunks limit 1").fetchone():
            db.execute(f"pragma user_version = {INDEX_VERSION}")  # nothing indexed yet, so nothing is out of date

    def needs_reindex(self) -> bool:
        """Whether passages were embedded by an earlier version, without their headings."""
        with closing(self._connect()) as db:
            return db.execute("pragma user_version").fetchone()[0] < INDEX_VERSION

    def reindex(self) -> dict:
        """Embeds every passage again, with its heading, and reads each book's author from its own file. Nothing is
        parsed again and nothing leaves this PC. Returns counts only."""
        with closing(self._connect()) as db:
            chunks = db.execute("select id, section, text from chunks order by id").fetchall()
            books = db.execute("select id, file from books where status = 'indexed' and shelf = 'Books'").fetchall()
        batch = self.config.embed_batch
        embeddings: list[list[float]] = []
        for start in range(0, len(chunks), batch):
            embeddings += self.models.embed([embed_text(c["section"], c["text"]) for c in chunks[start : start + batch]])
        authors = {b["id"]: read_author(self.settings.books_dir / b["file"]) for b in books}
        with closing(self._connect()) as db, db:
            for chunk, embedding in zip(chunks, embeddings, strict=True):
                db.execute("delete from vec_chunks where chunk_id = ?", (chunk["id"],))
                db.execute(
                    "insert into vec_chunks (chunk_id, embedding) values (?, ?)",
                    (chunk["id"], sqlite_vec.serialize_float32(embedding)),
                )
            for book_id, author in authors.items():
                db.execute("update books set author = ? where id = ?", (author, book_id))
            db.execute(f"pragma user_version = {INDEX_VERSION}")
        log.info("Reindexed the library: %d books, %d chunks", len(books), len(chunks))
        return {"books": len(books), "chunks": len(chunks)}

    def knows_word(self, word: str) -> bool:
        """Whether a word appears anywhere in her books, saved pages or downloaded articles. Search uses it to tell
        an unfamiliar word, which could be a name, from the vocabulary of her field. Nothing leaves this PC."""
        word = "".join(c for c in word.lower() if c.isalpha())
        if not word:
            return False
        with closing(self._connect()) as db:
            if db.execute("select 1 from chunks_fts where chunks_fts match ? limit 1", (f'"{word}"',)).fetchone():
                return True
        return bool(self.site_index is not None and self.site_index.knows_word(word))

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.settings.index_path)
        db.row_factory = sqlite3.Row
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.enable_load_extension(False)
        return db

    def books(self) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "select file, title, format, pages, chunks, status, error, shelf, source, evidence, url "
                "from books order by shelf, title"
            ).fetchall()
        return [dict(r) for r in rows]

    def latest_id(self) -> int:
        with closing(self._connect()) as db:
            return db.execute("select coalesce(max(id), 0) from books").fetchone()[0]

    def added_after(self, book_id: int) -> list[str]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "select title from books where status = 'indexed' and id > ?", (book_id,)
            ).fetchall()
        return [r["title"] for r in rows]

    def add_finding(self, finding, source) -> int:
        """Shelves one research result. Results seen before are skipped."""
        digest = hashlib.sha256(finding.text.encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            if db.execute("select 1 from books where sha256 = ?", (digest,)).fetchone():
                return 0
        page = Page(index=1, label="", section=finding.title, text=finding.text)
        title = f"{finding.title} ({finding.site})" if finding.site else finding.title
        return self._index(
            finding.url, title, "research", digest, [page],
            shelf=source.shelf, source=finding.site or source.label,
            evidence=finding.evidence or source.evidence, url=finding.url,
        )  # fmt: skip

    def web_page(self, url: str, text: str) -> dict | None:
        """The saved copy of this address, if its text hasn't changed since."""
        digest = hashlib.sha256(f"{url}\n{text}".encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            row = db.execute("select file, chunks, shelf from books where sha256 = ?", (digest,)).fetchone()
        return dict(row) if row else None

    def add_web_page(
        self, file: str, title: str, text: str, *, shelf: str, source: str, evidence: str, url: str
    ) -> dict:
        """Shelves a web page she saved. Saving the same address again replaces the earlier copy."""
        if shelf not in SHELVES:
            raise BookError(f"Shelf must be one of: {', '.join(SHELVES)}.")
        page = Page(index=1, label="", section=title, text=text)
        self._check_has_text([page])
        digest = hashlib.sha256(f"{url}\n{text}".encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            existing = db.execute("select file, chunks from books where sha256 = ?", (digest,)).fetchone()
            same_url = db.execute("select file from books where url = ? and format = 'web'", (url,)).fetchall()
        if existing:
            return {"file": existing["file"], "status": "already saved", "chunks": existing["chunks"]}
        for row in same_url:
            self.remove_book(row["file"])
        count = self._index(file, title, "web", digest, [page], shelf=shelf, source=source, evidence=evidence, url=url)
        return {"file": file, "status": "replaced" if same_url else "indexed", "chunks": count}

    def add_book(self, source: Path, shelf: str = "Books", label: str = "book", url: str = "") -> dict:
        """Parses and indexes one book or saved page. Failures are recorded so they can be reported."""
        if not source.is_file():
            raise NotFound("That file doesn't exist.")
        suffix = source.suffix.lower()
        if suffix not in self.config.book_extensions:
            raise BookError(f"Only {', '.join(self.config.book_extensions)} files can be added.")
        if shelf not in SHELVES:
            raise BookError(f"Shelf must be one of: {', '.join(SHELVES)}.")
        labels = self.settings.evidence_labels()
        if label not in labels:
            raise BookError(f"Source label must be one of: {', '.join(labels)}.")

        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        with closing(self._connect()) as db:
            existing = db.execute("select * from books where sha256 = ?", (digest,)).fetchone()
            if existing and existing["status"] == "indexed":
                return {"file": existing["file"], "status": "already indexed", "chunks": existing["chunks"]}
            if existing:
                db.execute("delete from books where id = ?", (existing["id"],))
                db.commit()

        stored = self.settings.books_dir / source.name
        if source.resolve() != stored.resolve():
            shutil.copy2(source, stored)
        try:
            title, pages = parse_file(stored)
            self._check_has_text(pages)
            count = self._index(
                stored.name, title, suffix.lstrip("."), digest, pages,
                shelf=shelf, source=label, evidence=labels[label], url=url,
                author=read_author(stored) if shelf == "Books" else "",
            )  # fmt: skip
        except BookError as e:
            self._record_failure(stored, suffix.lstrip("."), digest, e.message)
            return {"file": stored.name, "status": "failed", "chunks": 0, "error": e.message}
        return {"file": stored.name, "status": "indexed", "chunks": count}

    def remove_book(self, file: str) -> int:
        """Takes a book off the shelves and out of the index, by its file name. Its file stays in books\\, so it can be
        added again, for example after the reader improves. Returns how many entries were removed."""
        with closing(self._connect()) as db, db:
            rows = db.execute("select id from books where file = ?", (file,)).fetchall()
            for row in rows:
                for chunk in db.execute("select id from chunks where book_id = ?", (row["id"],)).fetchall():
                    db.execute("delete from chunks_fts where rowid = ?", (chunk["id"],))
                    db.execute("delete from vec_chunks where chunk_id = ?", (chunk["id"],))
                db.execute("delete from chunks where book_id = ?", (row["id"],))
                db.execute("delete from books where id = ?", (row["id"],))
        return len(rows)

    def add_upload(self, filename: str, data: str, shelf: str = "Books", label: str = "book") -> dict:
        """A book or saved page sent from the browser, such as from her Mac. Saved under its own name on her shelves."""
        path = save_named(self.settings.books_dir, filename, data, self.config.book_extensions, BOOK_UPLOAD_LIMIT)
        return self.add_book(path, shelf, label)

    def _check_has_text(self, pages: list[Page]) -> None:
        total = sum(len(p.text.strip()) for p in pages)
        if not pages or total / len(pages) < self.config.min_chars_per_page:
            raise BookError("This looks like a scanned book with no text layer. It needs OCR first.")

    def _record_failure(self, stored: Path, kind: str, digest: str, reason: str) -> None:
        with closing(self._connect()) as db:
            db.execute(
                "insert into books (file, title, format, sha256, status, error) "
                "values (?, ?, ?, ?, 'failed', ?)",
                (stored.name, stored.stem, kind, digest, reason),
            )
            db.commit()

    def _index(
        self, file: str, title: str, kind: str, digest: str, pages: list[Page],
        *, shelf: str, source: str, evidence: str, url: str, author: str = "",
    ) -> int:  # fmt: skip
        rows = [
            (page, text) for page in pages for text in chunk_text(page.text, self.config.chunk_chars)
        ]
        embeddings: list[list[float]] = []
        batch = self.config.embed_batch
        for start in range(0, len(rows), batch):
            embeddings += self.models.embed([embed_text(page.section, text) for page, text in rows[start : start + batch]])

        with closing(self._connect()) as db, db:
            book_id = db.execute(
                "insert into books (file, title, format, sha256, pages, chunks, status, shelf, source, evidence, url, author) "
                "values (?, ?, ?, ?, ?, ?, 'indexed', ?, ?, ?, ?, ?)",
                (file, title, kind, digest, len(pages), len(rows), shelf, source, evidence, url, author),
            ).lastrowid
            for (page, text), embedding in zip(rows, embeddings, strict=True):
                chunk_id = db.execute(
                    "insert into chunks (book_id, page_index, page_label, section, text) values (?, ?, ?, ?, ?)",
                    (book_id, page.index, page.label, page.section, text),
                ).lastrowid
                db.execute("insert into chunks_fts (rowid, section, text) values (?, ?, ?)", (chunk_id, page.section, text))
                db.execute(
                    "insert into vec_chunks (chunk_id, embedding) values (?, ?)",
                    (chunk_id, sqlite_vec.serialize_float32(embedding)),
                )
        log.info("Indexed a book: %d pages, %d chunks", len(pages), len(rows))
        return len(rows)

    def search(self, question: str, shelf: str | None = None, about: str | None = None) -> tuple[list[Passage], bool]:
        """Her shelves and the site articles, ranked together by how much of the question each passage holds.

        Covered means a returned passage holds most of the question's weight. Rare words weigh most, so a
        question about something the library has never seen isn't covered, however many common words match.

        `about` is for templated searches, like a protocol section's "root causes ... of {topic}": they're ranked
        by the whole phrase, but covered when a passage holds the topic's own words, counted plainly. Rarity would
        mislead there, because a new library may hold nothing but that topic.
        """
        question, by_author = self._named_authors(question)
        passages = self._search(question, by_author)
        if self.site_index is not None:
            passages += self.site_index.search(question, about=about)[0]
        if shelf in SHELVES:
            passages = [p for p in passages if p.shelf == shelf]
        # A page that only mentions the subject in passing is left out. Her books are never filtered this way: an old
        # herbal can give a plant one line. A protocol section's templated search is judged by its topic instead.
        if about is None:
            passages = [p for p in passages if p.shelf == "Books" or p.focus >= self.config.min_focus]
        # Coverage is decided over every candidate, so the order below can't change it.
        topic = Terms(about, self.settings.terms()) if about is not None else None
        if topic is None:
            covered = any(p.match >= self.config.coverage_min_share for p in passages)
        else:
            covered = bool(topic.words) and any(
                topic.share(f"{p.title} {p.section} {p.text}") >= self.config.coverage_min_share for p in passages
            )

        def about_topic(p: Passage) -> float:
            """For a protocol section: whether the source itself is about the topic, judged by its title. A page about
            thyroid nodules that mentions insulin resistance in passing shouldn't outrank one about insulin resistance."""
            return bucket(topic.share(f"{p.title} {p.section}")) if topic is not None and topic.words else 0.0

        def hers_first(p: Passage) -> int:
            """Her sources first (D35): a book or a page she saved, when it is about the subject, comes before every
            downloaded site article. The two indexes score on different scales, so they are tiered, not compared."""
            return 0 if not p.cached and p.subject > 0 and p.focus >= self.config.min_focus else 1

        # A book whose author the question names first, then her own sources ahead of cached web pages, then the
        # subject, then her books ahead of other shelves, then how much the passage is about the subject, then the
        # framing words. A stable sort keeps each source's own order between equal scores.
        low_value = re.compile("|".join(self.config.low_value_titles), re.IGNORECASE) if self.config.low_value_titles else None
        passages.sort(
            key=lambda p: (
                bool(low_value and low_value.search(p.title)), -about_topic(p), -p.by_author, hers_first(p),
                -bucket(p.subject),
                -shelf_rank(p), -bucket(p.focus), -bucket(p.match),
            )  # fmt: skip
        )
        return passages[: self.config.top_k + 2], covered

    def _named_authors(self, question: str) -> tuple[str, set[int]]:
        """An author's name in a question says which book to look in; it isn't what the question is about. Returns
        the question without those names, and the ids of the books they wrote. "Culpeper" is in neither the title nor
        the text of his herbal, so as a subject word it sent the search to pages that merely mention him."""
        with closing(self._connect()) as db:
            rows = db.execute("select id, author from books where status = 'indexed' and author != ''").fetchall()
        names: dict[str, set[int]] = {}
        for row in rows:
            for word in re.findall(r"\w+", row["author"].lower()):
                if len(word) >= MIN_AUTHOR_WORD and word not in STOP:
                    names.setdefault(word, set()).add(row["id"])
        books: set[int] = set()
        kept = question
        for word, ids in names.items():
            stripped = re.sub(rf"\b{re.escape(word)}(?:['’]s)?\b", " ", kept, flags=re.IGNORECASE)
            if stripped != kept:
                kept, books = stripped, books | ids
        if not books or not Terms(kept, self.settings.terms()).words:
            return question, set()  # "What did Culpeper say?" keeps his name: it is all there is to search for
        return " ".join(kept.split()), books

    def _search(self, question: str, by_author: set[int] | None = None) -> list[Passage]:
        """Hybrid search: keywords catch exact Latin names and drugs, vectors catch meaning."""
        by_author = by_author or set()
        terms = Terms(question, self.settings.terms())
        instruction = self.config.query_instruction
        vector = self.models.embed([f"Instruct: {instruction}\nQuery: {question}"])[0]
        limit = self.config.candidates
        with closing(self._connect()) as db:
            nearest = db.execute(
                "select chunk_id, distance from vec_chunks where embedding match ? and k = ?",
                (sqlite_vec.serialize_float32(vector), limit),
            ).fetchall()
            similarity = {r["chunk_id"]: 1 - r["distance"] for r in nearest}

            keyword_ids: list[int] = []
            if terms.words:
                keyword_ids = [
                    r["rowid"]
                    for r in db.execute(
                        "select rowid from chunks_fts where chunks_fts match ? order by rank limit ?",
                        (terms.match(), limit),
                    )
                ]
                total = db.execute("select count(*) from chunks").fetchone()[0]
                terms.weigh(
                    lambda q: db.execute("select count(*) from chunks_fts where chunks_fts match ?", (q,)).fetchone()[0],
                    total,
                )

            scores: dict[int, float] = {}
            for ranked in ([r["chunk_id"] for r in nearest], keyword_ids):
                for rank, chunk_id in enumerate(ranked):
                    scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (RRF_K + rank + 1)

            candidates = []
            for chunk_id, score in scores.items():
                row = db.execute(
                    "select c.text, c.page_label, c.section, b.id as book_id, b.title, b.shelf, b.evidence, b.url from chunks c "
                    "join books b on b.id = c.book_id where c.id = ?",
                    (chunk_id,),
                ).fetchone()
                words = f"{row['title']} {row['section']} {row['text']}"
                passage = Passage(
                    title=row["title"],
                    page=row["page_label"],
                    section=row["section"],
                    text=row["text"],
                    similarity=similarity.get(chunk_id, 0.0),
                    shelf=row["shelf"],
                    evidence=row["evidence"],
                    url=row["url"],
                    match=terms.share(words),
                    subject=terms.subject_share(words),
                    focus=terms.subject_focus(f"{row['title']} {row['section']}", row["text"]),
                )
                passage.by_author = row["book_id"] in by_author and passage.subject > 0
                candidates.append((score, passage))
        # A book whose author the question names first. Then most of the question's subject, then her books ahead of
        # her other shelves, then the passages that are about the subject ahead of ones that mention it once, then the
        # rest of its words, then meaning and keywords together. With no word in common at all, this is the plain
        # hybrid order.
        # The shelf has to count here too: these are the only passages of hers that reach the final ranking, and
        # research abstracts holding "herbal" and "actions" would otherwise push an old herbal's entry out.
        candidates.sort(
            key=lambda c: (-c[1].by_author, -bucket(c[1].subject), -shelf_rank(c[1]), -bucket(c[1].focus), -bucket(c[1].match), -c[0])
        )
        chosen: list[Passage] = []
        per_section: dict[tuple[str, str], int] = {}
        for _, passage in candidates:
            entry = (passage.title, passage.section)
            if per_section.get(entry, 0) >= PER_SECTION:
                continue
            per_section[entry] = per_section.get(entry, 0) + 1
            chosen.append(passage)
            if len(chosen) >= self.config.top_k:
                break
        return chosen
