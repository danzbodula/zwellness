"""The only code allowed to reach beyond 127.0.0.1.

Hosts come from config\\sources.toml, config\\sites.toml and her source settings.
Websites are only read where their robots.txt allows automated access.
"""

import tomllib
import urllib.robotparser
from urllib.parse import urljoin, urlsplit

import httpx

from momllm.config import Settings
from momllm.core.errors import AppError
from momllm.core.sites import SiteDirectory

MAX_REDIRECTS = 3
MAX_PAGE_BYTES = 3_000_000


class SourceUnavailable(AppError):
    """A source refused, blocked or failed. It is reported, and never worked around."""


class ResearchClient:
    def __init__(self, settings: Settings, sites: SiteDirectory | None = None) -> None:
        self.settings = settings
        self.sites = sites or SiteDirectory(settings)
        self.api_hosts = {s.host for s in settings.sources().values() if s.host}
        self.engine_hosts = {e["host"] for e in self.sites.engines.values()}
        self.timeout = settings.research.timeout_seconds
        self.user_agent = settings.research.user_agent
        self.headers = {"User-Agent": self.user_agent}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}

    def _check(self, url: str) -> None:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme != "https":
            raise SourceUnavailable("Only secure (https) addresses are used.")
        if host in self.api_hosts or host in self.engine_hosts:
            return
        if not self.sites.is_allowed_url(url):
            raise SourceUnavailable(f"{host} isn't allowed by your source settings.")
        if not self._robots_allow(url):
            raise SourceUnavailable(f"{host} asks automated tools not to read this page.")

    def _robots_allow(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        parser = self._robots.get(origin)
        if parser is None:
            parser = urllib.robotparser.RobotFileParser()
            try:
                response = httpx.get(f"{origin}/robots.txt", headers=self.headers, timeout=self.timeout)
                if response.status_code in (401, 403):
                    parser.disallow_all = True
                else:
                    parser.parse(response.text.splitlines() if response.status_code == 200 else [])
            except httpx.HTTPError:
                parser.disallow_all = True
            self._robots[origin] = parser
        return parser.can_fetch(self.user_agent, url)

    def crawl_delay(self, url: str) -> float:
        """The wait a site asks for in robots.txt, or zero."""
        self._robots_allow(url)
        parts = urlsplit(url)
        parser = self._robots.get(f"{parts.scheme}://{parts.netloc}")
        delay = parser.crawl_delay(self.user_agent) if parser else None
        return float(delay or 0)

    def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> httpx.Response:
        """Follows a few redirects by hand, checking every hop."""
        for _ in range(MAX_REDIRECTS + 1):
            self._check(url)
            try:
                response = httpx.get(
                    url,
                    params=params,
                    headers=self.headers | (headers or {}),
                    timeout=self.timeout,
                    follow_redirects=False,
                )
            except httpx.HTTPError as e:
                raise SourceUnavailable("The source couldn't be reached.") from e
            if response.is_redirect and "location" in response.headers:
                url, params = urljoin(str(response.url), response.headers["location"]), None
                continue
            if response.status_code == 404:
                return response
            if response.status_code != 200:
                raise SourceUnavailable(f"The source refused the request ({response.status_code}).")
            if len(response.content) > MAX_PAGE_BYTES:
                raise SourceUnavailable("The page was too large.")
            return response
        raise SourceUnavailable("The source redirected too many times.")

    def post(self, url: str, body: dict, headers: dict | None = None) -> httpx.Response:
        """Only for search engines, which take the query in the body."""
        if urlsplit(url).hostname not in self.engine_hosts:
            raise SourceUnavailable("Only search engines are sent POST requests.")
        try:
            response = httpx.post(
                url, json=body, headers=self.headers | (headers or {}), timeout=self.timeout, follow_redirects=False
            )
        except httpx.HTTPError as e:
            raise SourceUnavailable("The search engine couldn't be reached.") from e
        if response.status_code != 200:
            raise SourceUnavailable(f"The search engine refused the request ({response.status_code}).")
        return response

    def search_keys(self) -> dict[str, str]:
        """Keys she entered herself. Claude Code never writes or reads this file."""
        path = self.settings.search_keys_path
        if not path.exists():
            return {}
        with path.open("rb") as f:
            return {k: v for k, v in tomllib.load(f).items() if isinstance(v, str) and v.strip()}
