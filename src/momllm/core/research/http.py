"""The only code allowed to reach beyond 127.0.0.1. Hosts come from config\\sources.toml."""

from urllib.parse import urlsplit

import httpx

from momllm.config import Settings
from momllm.core.errors import AppError


class SourceUnavailable(AppError):
    """A source refused, blocked or failed. It is reported, and never worked around."""


class ResearchClient:
    def __init__(self, settings: Settings) -> None:
        self.allowed = {s.host for s in settings.sources().values()}
        self.timeout = settings.research.timeout_seconds
        self.headers = {"User-Agent": settings.research.user_agent}

    def get(self, url: str, params: dict | None = None) -> httpx.Response:
        host = urlsplit(url).hostname
        if host not in self.allowed:
            raise SourceUnavailable(f"{host} isn't on the allowed list.")
        try:
            response = httpx.get(
                url, params=params, headers=self.headers, timeout=self.timeout, follow_redirects=False
            )
        except httpx.HTTPError as e:
            raise SourceUnavailable("The source couldn't be reached.") from e
        if response.status_code == 404:
            return response
        if response.status_code != 200:
            raise SourceUnavailable(f"The source refused the request ({response.status_code}).")
        return response
