"""Web research and saved web pages, through the developer's web-search engine (rule 6's exception).

Kept apart from patient data: this is given only what she types on the Web research page or a web address she
saves. Nothing that holds notes, labs, chats or corrections imports it (see tests\\test_guards.py).

A saved page is categorized two ways:
- its evidence label comes from the site directory, never from what the site says about itself;
- its shelf is chosen by the local model from the page's opening text.
"""

import hashlib
import json
import logging
import re
import secrets
import threading
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urlsplit

from momllm.config import Settings
from momllm.core.errors import AppError, NotAllowed, NotFound
from momllm.core.formatting import tidy_answer
from momllm.core.hedging import (
    drop_false_dose_disclaimer,
    drop_false_dose_limit,
    drop_gatekeeping,
    drop_gatekeeping_block,
)
from momllm.core.jobs import JobQueue, Priority
from momllm.core.library import Library
from momllm.core.llm import ModelClient
from momllm.core.reference import add_missing_doses, reference_passages
from momllm.core.safety import fit_safety_note
from momllm.core.research.web_answer import WebAnswerer, WebFinding, WebSource
from momllm.core.research.websearch import (
    BlogPost,
    Cancelled,
    ModelEndpoint,
    WebAnswer,
    WebSearch,
    WebSearchError,
)
from momllm.core.links import is_listing
from momllm.core.sites import SiteDirectory
from momllm.core.terms import Terms

log = logging.getLogger("momllm")

# Where a blog post's own text ends and the site's boilerplate begins: share buttons, then teasers for other posts,
# which would otherwise be saved, and cited, as part of this page.
TAIL_MARKER = re.compile(
    r"^#{0,6}\s*(related posts?|related articles?|you may also like|more posts|share( this( post)?)?:?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def trim_tail(text: str) -> str:
    """Cuts the page at the first share or related-posts heading in its second half."""
    for match in TAIL_MARKER.finditer(text):
        if match.start() > len(text) // 2:
            return text[: match.start()].rstrip()
    return text


def clean_title(title: str, host: str) -> str:
    """Drops a trailing site name, as in "A post - Joyful Heart House Calls"."""
    title = " ".join(title.split())
    for separator in (" | ", " - ", " – ", " — "):
        head, found, tail = title.rpartition(separator)
        squashed = re.sub(r"[^a-z0-9]", "", tail.lower())
        if found and head and squashed and squashed in host.replace(".", "").replace("-", ""):
            return head
    return title


# The shelves a web page can go on. Books is for her books only.
PAGE_SHELVES = ["Conditions", "Supplements", "Protocols", "Safety and Interactions", "Labs and Biomarkers", "Websites"]
FALLBACK_SHELF = "Websites"


class WebDesk:
    def __init__(
        self,
        settings: Settings,
        engine: WebSearch,
        sites: SiteDirectory,
        library: Library,
        models: ModelClient,
        endpoint: Callable[[], ModelEndpoint] | None = None,
        release: Callable[[], None] | None = None,
        jobs: JobQueue | None = None,
        site_index=None,
    ) -> None:
        self.settings = settings
        self.engine = engine
        self.sites = sites
        self.library = library
        self.models = models
        self.jobs = jobs  # a crawl saves each post as its own job, so her questions can go between them
        self._endpoint = endpoint  # loads the writer model and says where the engine reaches it
        self._release = release  # unloads it afterwards, so it doesn't starve the rest of the PC
        self.site_index = site_index  # the downloaded holistic sites, to top up a topic's articles
        self.answerer = WebAnswerer(settings, engine, sites, models, site_index, self._her_sources)  # Search mode
        self.crawls = CrawlLog(settings.data_root / "index" / "web-crawls")
        self._crawl_lock = threading.Lock()
        self._active: str | None = None

    # ---- Save one page ----

    def save_page(self, url: str) -> dict:
        """Reads any page she chose, shelves it and adds it to her library. Runs on the job queue."""
        page = self.engine.fetch(url, self.settings.websearch.page_chars)
        return self._store(page.url or url.strip(), page.title, page.text, via=page.via)

    def save_link(self, url: str) -> dict:
        """A link she pasted in chat. A blog post is read as a post (cleaner text, with its date); anything else
        is read as a page. Runs on the job queue."""
        try:
            posts = [p for p in self.engine.blog(url, latest=1) if p.content_markdown.strip()]
        except WebSearchError:
            posts = []
        if posts:
            return self.save_post(posts[0])
        return self.save_page(url)

    def save_post(self, post: BlogPost) -> dict:
        return self._store(post.url, post.title, post.content_markdown, via=post.fetched_via, date=post.date)

    def _store(self, url: str, raw_title: str, raw_text: str, *, via: str, date: str = "") -> dict:
        host = (urlsplit(url).hostname or "").lower()
        title = clean_title(raw_title or "", host) or host or "Saved page"
        text = trim_tail(raw_text)
        category = self.sites.category_of(host)
        site = self.sites.site_name(host)
        evidence = self.sites.labels.get(category, self.sites.labels["unknown"])
        about = {"title": title, "url": url, "site": site, "category": category, "evidence": evidence, "via": via,
                 "date": date, "chars": len(text)}  # fmt: skip

        existing = self.library.web_page(url, text)  # unchanged since it was saved: no model needed
        if existing:
            return about | existing | {"status": "already saved"}

        shelf = self.choose_shelf(title, text)
        file = self._write_copy(url, title, site, evidence, shelf, text, date)
        result = self.library.add_web_page(file.name, title, text, shelf=shelf, source=site, evidence=evidence, url=url)
        log.info("Saved a web page: shelf %s, %s chunks, via %s", shelf, result["chunks"], via)
        return about | result | {"shelf": shelf}

    def choose_shelf(self, title: str, text: str) -> str:
        """The local model picks one shelf. A reply that isn't a shelf puts the page on Websites."""
        opening = text[: self.settings.websearch.shelve_chars]
        messages = [
            {"role": "system", "content": self.settings.prompt("shelve_page")},
            {
                "role": "user",
                "content": f"<page>\nTitle: {title}\n\n{opening}\n</page>\n\n"
                f"Reply with exactly one of: {', '.join(PAGE_SHELVES)}",
            },
        ]
        try:
            reply = self.models.chat(messages, max_tokens=20, temperature=0).strip().strip('."*').lower()
        except AppError:
            return FALLBACK_SHELF
        return next((s for s in PAGE_SHELVES if s.lower() == reply), FALLBACK_SHELF)

    def _write_copy(self, url: str, title: str, site: str, evidence: str, shelf: str, text: str, date: str = ""):
        """A Markdown copy beside her books, with front matter, so it can be re-added if the index is rebuilt.
        Named by date and title, as 2025-10-01-pots-or-low-ferritin-....md; the address's digest ends the name."""
        folder = self.settings.books_dir
        folder.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
        path = folder / f"{date if DATE.match(date) else 'web'}-{slugify(title)[:60]}-{digest}.md"
        for older in folder.glob(f"*-{digest}.md"):  # an earlier copy of this address, under an older title
            if older != path:
                older.unlink()
        saved = datetime.now(UTC).date().isoformat()
        front = "\n".join([
            "---", f"title: {_yaml(title)}", f"date: {date or ''}", f"source: {url}", f"slug: {urlsplit(url).path.strip('/').split('/')[-1]}",
            f"site: {_yaml(site)}", f"label: {_yaml(evidence)}", f"shelf: {shelf}", f"saved: {saved}", "---", "",
        ])  # fmt: skip
        path.write_text(f"{front}\n# {title}\n\n{text}\n", encoding="utf-8")
        return path

    # ---- Go through a blog ----

    def start_crawl(self, url: str, latest: int = 0) -> dict:
        """Reads a blog's posts, then saves each as its own job. One crawl at a time. Progress is in `crawl()`."""
        if self.jobs is None:
            raise AppError("Saving a blog needs the job queue.")
        self.engine.check()
        with self._crawl_lock:
            if self._active and self.crawls.get(self._active)["state"] in RUNNING:
                raise NotAllowed("A blog is already being saved. Stop it first, or wait for it to finish.")
            record = self.crawls.new(url.strip(), latest)
            self._active = record["id"]
        threading.Thread(target=self._crawl, args=(record["id"],), name="web-crawl", daemon=True).start()
        return record

    def crawl(self, crawl_id: str) -> dict:
        record = self.crawls.get(crawl_id)
        if record["state"] in RUNNING and crawl_id != self._active:
            record = self.crawls.update(crawl_id, state="stopped", error="The app restarted.", finished=True)
        return record

    def stop_crawl(self, crawl_id: str) -> dict:
        record = self.crawls.get(crawl_id)
        if record["state"] in RUNNING:
            record = self.crawls.update(crawl_id, stop=True)
            if record["state"] == "reading" and self.engine.running == "blog":
                self.engine.cancel()
        return record

    def _crawl(self, crawl_id: str) -> None:
        record = self.crawls.get(crawl_id)
        cap = self.settings.websearch.blog_max_posts
        try:
            posts = self.engine.blog(record["url"], latest=record["latest"] or cap)
        except Cancelled:
            self.crawls.update(crawl_id, state="stopped", finished=True)
            return
        except AppError as e:
            self.crawls.update(crawl_id, state="failed", error=e.message, finished=True)
            return
        truncated = len(posts) >= cap and not record["latest"]
        posts = posts[:cap]
        self.crawls.update(
            crawl_id, state="saving", total=len(posts), truncated=truncated,
            words=sum(p.word_count for p in posts), via=sorted({p.fetched_via for p in posts if p.fetched_via}),
            posts=[{"title": clean_title(p.title, urlsplit(p.url).hostname or ""), "date": p.date, "url": p.url,
                    "words": p.word_count, "status": "waiting", "shelf": ""} for p in posts],
        )  # fmt: skip
        for index, post in enumerate(posts):
            if self.crawls.get(crawl_id).get("stop"):
                self.crawls.update(crawl_id, state="stopped", finished=True)
                return
            self.crawls.set_post(crawl_id, index, status="saving")
            try:
                saved = self.jobs.run("web-save", lambda p=post: self.save_post(p), Priority.BATCH)
                status = "already saved" if saved["status"] == "already saved" else "saved"
                self.crawls.set_post(crawl_id, index, status=status, shelf=saved.get("shelf", ""))
            except AppError as e:
                self.crawls.set_post(crawl_id, index, status="failed", error=e.message)
        self.crawls.update(crawl_id, state="done", finished=True)

    # ---- Build the library from her topics ----

    def topics(self) -> dict:
        data = self.settings.library_topics()
        return {"topics": data.get("topics", []), "per_topic": data.get("per_topic", 3)}

    def start_build(self, topics: list[str] | None = None, per_topic: int | None = None) -> dict:
        """For each topic: a web search, keeping only articles from sites the directory marks holistic, topped up from
        the local site index (the same sites); then each article is saved as its own job. One run at a time."""
        if self.jobs is None:
            raise AppError("Building the library needs the job queue.")
        self.engine.check()
        plan = self.topics()
        topics = [t.strip() for t in (topics or plan["topics"]) if t.strip()]
        if not topics:
            raise AppError("There are no topics to build from. Add some to config\\library_topics.toml.")
        with self._crawl_lock:
            if self._active and self.crawls.get(self._active)["state"] in RUNNING:
                raise NotAllowed("The library is already being built or a blog saved. Stop it first, or wait.")
            record = self.crawls.new("", 0)
            record = self.crawls.update(record["id"], kind="build", topics=topics, per_topic=per_topic or plan["per_topic"])
            self._active = record["id"]
        threading.Thread(target=self._build, args=(record["id"],), name="library-build", daemon=True).start()
        return record

    def _holistic_pages(self, topic: str, wanted: int, taken: set[str]) -> list[dict]:
        """Articles on a topic from holistic sites only, new to her library: web search first, then the site index."""
        found: list[dict] = []

        def consider(url: str, title: str) -> None:
            host = (urlsplit(url).hostname or "").lower()
            if len(found) >= wanted or url in taken or is_listing(url) or self.sites.category_of(host) != "holistic":
                return
            taken.add(url)
            found.append({"title": clean_title(title, host) or host, "url": url, "site": self.sites.site_name(host)})

        try:
            for result in self.engine.search(topic, top=10):
                consider(result.url, result.title)
        except WebSearchError as e:
            log.warning("Library build: web search failed for a topic: %s", type(e).__name__)
        if len(found) < wanted and self.site_index is not None:
            passages, _ = self.site_index.search(topic, limit=12, about=topic)
            for p in passages:
                consider(p.url, p.section or p.title)
        return found

    def _build(self, build_id: str) -> None:
        record = self.crawls.get(build_id)
        taken = {b["url"] for b in self.library.books() if b.get("url")}
        items: list[dict] = []
        for topic in record["topics"]:
            if self.crawls.get(build_id).get("stop"):
                self.crawls.update(build_id, state="stopped", finished=True)
                return
            self.crawls.update(build_id, searching=topic)
            for page in self._holistic_pages(topic, record["per_topic"], taken):
                items.append(page | {"topic": topic, "date": "", "words": 0, "status": "waiting", "shelf": ""})
        self.crawls.update(build_id, state="saving", searching="", total=len(items), posts=items, via=["web search"])
        for index, item in enumerate(items):
            if self.crawls.get(build_id).get("stop"):
                self.crawls.update(build_id, state="stopped", finished=True)
                return
            self.crawls.set_post(build_id, index, status="saving")
            try:
                saved = self.jobs.run("web-save", lambda u=item["url"]: self.save_link(u), Priority.BATCH)
                status = "already saved" if saved["status"] == "already saved" else "saved"
                words = len(saved.get("text", "").split()) if saved.get("text") else round(saved.get("chars", 0) / 6)
                self.crawls.set_post(build_id, index, status=status, shelf=saved.get("shelf", ""), words=words,
                                     title=saved.get("title") or item["title"])  # fmt: skip
            except AppError as e:
                self.crawls.set_post(build_id, index, status="failed", error=e.message)
        self.crawls.update(build_id, state="done", finished=True)

    # ---- Web research ----

    def search(self, query: str) -> list[dict]:
        """Search results, each with its site's label from the directory."""
        return [self._labeled(r.model_dump()) for r in self.engine.search(query)]

    def ask(self, question: str, depth: str = "standard") -> dict:
        """The engine plans its own searches, reads pages and answers with numbered sources. Runs on the job queue."""
        if self._endpoint is None:
            raise AppError("Web research needs the local model, and it isn't set up.")
        try:
            answer: WebAnswer = self.engine.ask(question, depth, self._endpoint())
        finally:
            if self._release:
                self._release()
        result = answer.model_dump()
        result["sources"] = [self._labeled(s) for s in result["sources"]]
        return result

    def _her_sources(self, question: str) -> tuple[list, bool]:
        """Search mode's first step, on this PC: the starter reference's entry for any herb the question names (its
        usual dose, so a dose question can be settled without a search), then her shelves."""
        entries, label = self.settings.reference()
        refs = reference_passages(question, entries, label, by_condition=False)
        passages, covered = self.library.search(question)
        if not refs:
            return passages, covered
        return refs + (passages if covered else []), True

    def answer_for_chat(self, question: str) -> dict:
        """Search mode in a chat: answers from her sources first, then plans searches and reads pages, in at most
        the configured rounds. It is given one question and never the chat's history or corrections."""
        try:
            finding = self.answerer.answer(question, step=self._note)
        finally:
            if self._release:
                self._release()
        return self._chat_answer(finding, question)

    def expand_answer(self, question: str, answer: dict) -> str:
        """The "whole protocol" button: the same saved pages, a long-form answer. No new search and no query
        leaves the PC; the writer only rereads the sources the short answer already used."""
        sources = answer.get("web_sources") or [
            {
                "number": c.get("number"),
                "title": c.get("title", ""),
                "url": c.get("url", ""),
                "text": c.get("excerpt", ""),
            }
            for c in answer.get("citations", [])
        ]
        if not sources:
            raise AppError("That answer has no saved sources to expand from.")
        try:
            return self.answerer.expand(question, answer.get("answer", ""), sources)
        finally:
            if self._release:
                self._release()

    def _with_usual_doses(self, finding: WebFinding) -> WebFinding:
        """The pages named a treatment but not its amount: the reference's dose is added, cited, and the answer no
        longer counts as missing it. Only for what the answer itself names, never a treatment the pages didn't raise."""
        entries, label = self.settings.reference()
        known = {s.title for s in finding.sources}
        refs = [p for p in reference_passages(finding.answer, entries, label, by_condition=False) if p.title not in known]
        start = len(finding.sources) + 1
        answer = add_missing_doses(finding.answer, refs, entries, start)
        if answer == finding.answer:
            return finding
        finding.answer = answer
        finding.sources = [
            *finding.sources,
            *(
                WebSource(number=start + i, title=p.title, url="", text=p.text, site="", category="yours", evidence=label, round=0)
                for i, p in enumerate(refs)
            ),
        ]
        if finding.verdict == "partial":
            finding.settled = True
        if re.search(r"\bdos", finding.missing, re.IGNORECASE):
            finding.missing = ""
        return finding

    def _chat_answer(self, finding: WebFinding, question: str) -> dict:
        """A web finding in the same shape as an answer from her shelves, so the chat draws it the same way."""
        finding = self._with_usual_doses(finding)
        cited = _cited_sources(f"{finding.answer}\n{finding.safety_note}", finding.sources)
        sources = [
            {
                "number": s.number,
                "source": s.site or s.evidence,
                "title": s.title,
                "page": s.page,
                "section": s.section,
                "evidence": s.evidence,
                "url": s.url,
                "excerpt": _excerpt(s.text),
            }
            for s in cited
        ]
        if finding.settled or (finding.verdict == "definitive" and finding.sources):
            notice = ""
        elif "general knowledge" in finding.answer.lower():
            # The pages fell short, so the answer says what a practitioner would; the banner says so without
            # rejecting the answer under it.
            notice = f"No page settled this, so parts are general knowledge. {finding.missing}".strip()[:400]
        elif finding.sources:
            missing = finding.missing or "The pages don't settle it."
            notice = f"No definitive answer found. {missing}"[:400]
        else:
            notice = "No pages that answer that question came up."
        answer = drop_gatekeeping_block(
            drop_false_dose_limit(drop_false_dose_disclaimer(finding.answer))
        ).strip()
        answer = tidy_answer(answer)
        saved_sources = [
            {"number": s.number, "title": s.title, "url": s.url, "text": s.text}
            for s in cited
        ]
        # The note is about what the answer recommends: off-answer bullets go, and each herb the answer names gets its
        # standard caution, so a Search answer never ends with an empty note while recommending three supplements.
        note = fit_safety_note(f"{question}\n{answer}", drop_gatekeeping(finding.safety_note), self.settings.herb_cautions(),
                               self.settings.reference()[0])  # fmt: skip
        return {
            "answer": answer or "I couldn't find a definitive answer to that.",
            "safety_note": note.strip(),
            "covered": bool(finding.sources),
            "notice": notice,
            "citations": sources,
            "uncited": not sources,
            "corrections_applied": [],
            "research_requests": [],
            "tools_called": ["web_search"] if finding.queries else (["your_sources"] if finding.sources else []),
            "suggested_search": "",
            "mode": "web",
            "title": finding.title,
            "web_sources": saved_sources,
            "web": {
                "verdict": finding.verdict,
                "settled": finding.settled,
                "missing": finding.missing,
                "expandable": bool(saved_sources),
                "queries": finding.queries,
                "rounds": finding.rounds,
                "elapsed": finding.elapsed,
                "read": [{"title": s.title[:160], "url": s.url, "round": s.round} for s in finding.sources],
            },
        }

    def _note(self, text: str) -> None:
        """The latest step, for the chat to show while it waits."""
        self.engine.progress = text

    def doctor(self) -> dict:
        return self.engine.doctor(self._endpoint() if self._endpoint else None).model_dump()

    def status(self) -> dict:
        return {"available": self.engine.available(), "running": self.engine.running, "progress": self.engine.progress}

    def cancel(self) -> dict:
        self.answerer.stop()
        return {"cancelled": self.engine.cancel()}

    def _labeled(self, item: dict) -> dict:
        host = (urlsplit(item.get("url", "")).hostname or "").lower()
        category = self.sites.category_of(host)
        return item | {"site": self.sites.site_name(host), "category": category, "evidence": self.sites.labels[category]}


RUNNING = {"reading", "saving"}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def slugify(text: str) -> str:
    """A file-safe name: "OMAD – What the heck is that?" becomes omad-what-the-heck-is-that."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-") or "page"


SOURCE_MARK = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def _cited_sources(text: str, sources) -> list:
    """The pages the answer actually points at, so the list doesn't show every page read and no more."""
    numbers = sorted({int(n) for group in SOURCE_MARK.findall(text) for n in group.split(",")})
    return [s for s in sources if s.number in numbers]


def _excerpt(text: str, chars: int = 900) -> str:
    """Enough of a page to check a point against, shown on her own screen only."""
    flat = " ".join(text.split())
    return flat if len(flat) <= chars else flat[:chars].rsplit(" ", 1)[0] + " …"


def _yaml(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)  # a JSON string is a valid YAML scalar


class CrawlLog:
    """Each crawl's progress as a small JSON file, so the chat can show it again after a restart. It holds post
    titles and addresses from public blogs only, never page text."""

    def __init__(self, folder) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, crawl_id: str):
        if not re.fullmatch(r"wc-[0-9a-f]{12}", crawl_id):
            raise NotFound("That blog crawl doesn't exist.")
        return self.folder / f"{crawl_id}.json"

    def new(self, url: str, latest: int) -> dict:
        record = {
            "id": f"wc-{secrets.token_hex(6)}", "url": url, "latest": latest, "state": "reading", "total": 0,
            "words": 0, "via": [], "truncated": False, "posts": [], "error": "", "stop": False,
            "started_at": datetime.now(UTC).isoformat(timespec="seconds"), "finished_at": "",
        }  # fmt: skip
        self._write(record)
        return self._public(record)

    def get(self, crawl_id: str) -> dict:
        path = self._path(crawl_id)
        if not path.exists():
            raise NotFound("That blog crawl doesn't exist.")
        with self._lock:
            record = json.loads(path.read_text(encoding="utf-8"))
        return self._public(record)

    def update(self, crawl_id: str, finished: bool = False, **changes) -> dict:
        with self._lock:
            path = self._path(crawl_id)
            record = json.loads(path.read_text(encoding="utf-8")) | changes
            if finished:
                record["finished_at"] = datetime.now(UTC).isoformat(timespec="seconds")
            path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        return self._public(record)

    def set_post(self, crawl_id: str, index: int, **changes) -> None:
        with self._lock:
            path = self._path(crawl_id)
            record = json.loads(path.read_text(encoding="utf-8"))
            record["posts"][index] |= changes
            path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")

    def _write(self, record: dict) -> None:
        with self._lock:
            self._path(record["id"]).write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def _public(record: dict) -> dict:
        posts = record["posts"]
        counts = {s: sum(p["status"] == s for p in posts) for s in ("saved", "already saved", "failed")}
        current = next((p["title"] for p in posts if p["status"] == "saving"), "")
        return record | {"saved": counts["saved"], "already": counts["already saved"], "failed": counts["failed"],
                         "done": sum(counts.values()), "current": current}  # fmt: skip
