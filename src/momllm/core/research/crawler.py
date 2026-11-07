"""Downloads holistic sites' articles for the local index. It sends no search words.

It reads each site's public WordPress API, honors robots.txt and its crawl delay,
waits between requests, and runs only when she starts it.
"""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from momllm.config import Settings
from momllm.core.errors import NotAllowed
from momllm.core.research.connectors import MIN_PAGE_CHARS, strip_html
from momllm.core.research.http import ResearchClient, SourceUnavailable
from momllm.core.site_index import SiteIndex

log = logging.getLogger("momllm")
FIELDS = "link,title,content,date,modified"


class SiteCrawler:
    def __init__(self, settings: Settings, client: ResearchClient, index: SiteIndex) -> None:
        self.settings = settings.site_index
        self.client = client
        self.index = index
        self.progress: dict[str, dict] = {}
        self.running = False
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self, sites: list[str] | None = None, max_posts: int | None = None) -> dict:
        """Starts a download in the background. Searching keeps working while it runs."""
        with self._lock:
            if self.running:
                raise NotAllowed("A download is already running.")
            domains = self._domains(sites)
            if not domains:
                raise NotAllowed("No holistic sites are switched on in your settings.")
            self.running = True
            self.progress = {d: {"saved": 0, "status": "waiting"} for d in domains}
        self._thread = threading.Thread(target=self._run, args=(domains, max_posts), daemon=True)
        self._thread.start()
        return self.status()

    def _domains(self, sites: list[str] | None) -> list[str]:
        allowed = self.client.sites.searchable_sites("wordpress")
        if not sites:
            return allowed
        unknown = [s for s in sites if s not in allowed]
        if unknown:
            raise NotAllowed(f"These sites can't be downloaded, or are switched off: {', '.join(unknown)}.")
        return sites

    def _run(self, domains: list[str], max_posts: int | None) -> None:
        try:
            with ThreadPoolExecutor(self.settings.workers) as pool:
                list(pool.map(lambda d: self.crawl_site(d, max_posts), domains))
        finally:
            self.running = False

    def wait(self) -> None:
        if self._thread:
            self._thread.join()

    def status(self) -> dict:
        saved = sum(p["saved"] for p in self.progress.values())
        return {"running": self.running, "saved": saved, "sites": self.progress, "index": self.index.summary()}

    def crawl_site(self, domain: str, max_posts: int | None = None) -> None:
        """Fetches new and changed articles, newest first, until the site runs out or the limit is reached."""
        limit = max_posts or self.settings.max_posts_per_site
        newest = self.index.state(domain)["newest_modified"]
        progress = self.progress.setdefault(domain, {"saved": 0, "status": "waiting"})
        progress["status"] = "downloading"
        url = f"https://{domain}/wp-json/wp/v2/posts"
        seen_newest, page, status = newest, 1, "done"

        while progress["saved"] < limit:
            params = {"per_page": self.settings.per_page, "page": page, "_fields": FIELDS, "orderby": "modified", "order": "desc"}
            if newest:
                params["modified_after"] = newest
            try:
                response = self.client.get(url, params)
            except SourceUnavailable as e:
                status = "done" if page > 1 else e.message  # running past the last page counts as finished
                break
            if response.status_code == 404:
                status = "no public article list"
                break
            try:
                posts = response.json()
            except ValueError:
                status = "unreadable reply"
                break
            if not isinstance(posts, list) or not posts:
                break
            for post in posts:
                text = strip_html(post.get("content", {}).get("rendered", ""))
                if len(text) < MIN_PAGE_CHARS or not post.get("link"):
                    continue
                modified = str(post.get("modified", ""))
                self.index.upsert(
                    domain,
                    post["link"],
                    strip_html(post.get("title", {}).get("rendered", "")) or post["link"],
                    str(post.get("date", ""))[:10],
                    modified,
                    text,
                )
                seen_newest = max(seen_newest, modified)
                progress["saved"] += 1
            if page >= int(response.headers.get("x-wp-totalpages", page)):
                break
            page += 1
            time.sleep(max(self.settings.delay_seconds, self.client.crawl_delay(url)))

        progress["status"] = status
        self.index.finish(domain, seen_newest, status)
        log.info("Site index: %s, %d articles, %s", domain, progress["saved"], status)
