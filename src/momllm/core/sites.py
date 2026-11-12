"""The site directory and her source settings: a block list, and whether unlisted sites are used.

No network code here, so patient-side code may use it to filter local search.
"""

import json
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from momllm.config import Settings
from momllm.core.errors import NotAllowed

CATEGORIES = ("holistic", "research", "conventional", "contested")
UNKNOWN = "unknown"  # every site the directory doesn't list: blocked and allowed as one


class Prefs(BaseModel):
    blocked: list[str] = Field(default_factory=list)
    allowed: list[str] = Field(default_factory=list)  # overrides a blocked category for one name
    unknown_sites: bool = False


class SiteDirectory:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        data = settings.site_directory()
        self.sites: dict[str, dict] = data["sites"]
        self.labels: dict[str, str] = data["labels"]
        self.engines: dict[str, dict] = data.get("engines", {})

    def prefs(self) -> Prefs:
        """Her settings. A file saved while the holistic lean existed still opens: the lean is ignored."""
        path = self.settings.source_prefs_path
        return Prefs.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else Prefs()

    def save(self, prefs: Prefs) -> Prefs:
        path = self.settings.source_prefs_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(prefs.model_dump_json(indent=2), encoding="utf-8")
        return prefs

    def _names(self) -> set[str]:
        return set(self.sites) | set(CATEGORIES) | {UNKNOWN}

    def block(self, name: str) -> Prefs:
        name = name.lower()
        if name not in self._names():
            raise NotAllowed(f"There's no site or category called {name}.")
        prefs = self.prefs()
        prefs.blocked = sorted(set(prefs.blocked) | {name})
        prefs.allowed = [a for a in prefs.allowed if a != name]
        return self.save(prefs)

    def allow(self, name: str) -> Prefs:
        name = name.lower()
        if name not in self._names():
            raise NotAllowed(f"There's no site or category called {name}.")
        prefs = self.prefs()
        prefs.blocked = [b for b in prefs.blocked if b != name]
        if name not in CATEGORIES and name != UNKNOWN:
            prefs.allowed = sorted(set(prefs.allowed) | {name})
        return self.save(prefs)

    def set_unknown(self, on: bool) -> Prefs:
        """Her "Use unlisted sites" switch. Off blocks every unlisted site, which is what Search obeys."""
        prefs = self.prefs()
        prefs.unknown_sites = on
        prefs.blocked = sorted((set(prefs.blocked) - {UNKNOWN}) | (set() if on else {UNKNOWN}))
        return self.save(prefs)

    def _domain(self, host: str) -> str | None:
        """The directory's name for a host, with or without www and for its subdomains."""
        host = host.lower()
        for domain in self.sites:
            bare = domain.removeprefix("www.")
            if host in {domain, bare} or host.endswith(f".{bare}"):
                return domain
        return None

    def is_blocked(self, host: str, prefs: Prefs | None = None) -> bool:
        """The provider's own block: the site, or its whole category, unless she allowed the site by name."""
        prefs = prefs or self.prefs()
        domain = self._domain(host) or host.lower()
        if domain in prefs.allowed:
            return False
        return domain in prefs.blocked or self.category_of(host) in prefs.blocked

    def source_key(self, url: str) -> str:
        """Pages sharing a key are one source: a site, or several sites under one owner. Each paper in a research
        database is its own source."""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        domain = self._domain(host)
        if domain is None:
            return host.removeprefix("www.")
        site = self.sites[domain]
        return f"{host}{parts.path}" if site.get("database") else site.get("family", domain)

    def category_of(self, host: str) -> str:
        host = host.lower()
        for domain, site in self.sites.items():
            if host == domain or host.endswith(f".{domain.removeprefix('www.')}") or host == domain.removeprefix("www."):
                return site["category"]
        return "unknown"

    def site_name(self, host: str) -> str:
        for domain, site in self.sites.items():
            if host.lower() in {domain, domain.removeprefix("www.")}:
                return site["name"]
        return host

    def is_used(self, host: str, prefs: Prefs | None = None) -> bool:
        """Whether a site may be read: a listed site she hasn't blocked, or an unlisted one when she uses those.
        A listed site's subdomains are blocked and allowed with it."""
        prefs = prefs or self.prefs()
        host = host.lower()
        domain = self._domain(host) or host
        category = self.category_of(host)
        if domain in prefs.allowed:
            return True
        if domain in prefs.blocked or category in prefs.blocked:
            return False
        if category == "unknown":
            return prefs.unknown_sites
        return True

    def searchable_sites(self, kind: str) -> list[str]:
        prefs = self.prefs()
        return [d for d, site in self.sites.items() if site.get("search") == kind and self.is_used(d, prefs)]

    def label(self, host: str) -> str:
        return self.labels[self.category_of(host)]

    def is_allowed_url(self, url: str) -> bool:
        return self.is_used(urlsplit(url).hostname or "")

    def allowed_sites(self) -> set[str]:
        prefs = self.prefs()
        return {domain for domain in self.sites if self.is_used(domain, prefs)}

    def listing(self) -> dict:
        prefs = self.prefs()
        return {
            # The switch shows what Search does: it reads unlisted sites unless she has blocked them.
            "prefs": json.loads(prefs.model_dump_json()) | {"unknown_sites": UNKNOWN not in prefs.blocked},
            "sites": [
                {
                    "name": domain,
                    "label": site["name"],
                    "category": site["category"],
                    "searchable": bool(site.get("search")),
                    "used": self.is_used(domain, prefs),
                }
                for domain, site in self.sites.items()
            ],
        }
