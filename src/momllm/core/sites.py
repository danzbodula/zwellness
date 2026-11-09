"""The site directory and her source settings: the holistic knob, blocks and allows.

No network code here, so patient-side code may use it to filter local search.
"""

import json
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from momllm.config import Settings
from momllm.core.errors import NotAllowed

CATEGORIES = ("holistic", "research", "conventional", "contested")
RELIABLE = "reliable"
GENERAL = "general"
LEVELS = (RELIABLE, GENERAL)
DEFAULT_LEAN = 7
UNKNOWN_WEIGHT = 0.2
RESEARCH_WEIGHT = 0.6


class Prefs(BaseModel):
    lean: int = DEFAULT_LEAN  # 0 = conventional only, 10 = holistic only
    blocked: list[str] = Field(default_factory=list)
    allowed: list[str] = Field(default_factory=list)  # overrides a blocked category for one name
    unknown_sites: bool = False
    levels: dict[str, str] = Field(default_factory=dict)  # the provider's own reliability level for a site


def weight(category: str, lean: int) -> float:
    """How much a category counts at this knob setting. Zero means it isn't used."""
    share = lean / 10
    return {
        "holistic": share,
        "contested": share,
        "research": RESEARCH_WEIGHT,
        "conventional": 1 - share,
        "mixed": 1.0,
    }.get(category, UNKNOWN_WEIGHT)


class SiteDirectory:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        data = settings.site_directory()
        self.sites: dict[str, dict] = data["sites"]
        self.labels: dict[str, str] = data["labels"]
        self.engines: dict[str, dict] = data.get("engines", {})

    def prefs(self) -> Prefs:
        path = self.settings.source_prefs_path
        return Prefs.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else Prefs()

    def save(self, prefs: Prefs) -> Prefs:
        if not 0 <= prefs.lean <= 10:
            raise NotAllowed("The holistic lean goes from 0 to 10.")
        path = self.settings.source_prefs_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(prefs.model_dump_json(indent=2), encoding="utf-8")
        return prefs

    def _names(self) -> set[str]:
        return set(self.settings.sources()) | set(self.sites) | set(CATEGORIES)

    def block(self, name: str) -> Prefs:
        name = name.lower()
        if name not in self._names():
            raise NotAllowed(f"There's no source, site or category called {name}.")
        prefs = self.prefs()
        prefs.blocked = sorted(set(prefs.blocked) | {name})
        prefs.allowed = [a for a in prefs.allowed if a != name]
        return self.save(prefs)

    def allow(self, name: str) -> Prefs:
        name = name.lower()
        if name not in self._names():
            raise NotAllowed(f"There's no source, site or category called {name}.")
        prefs = self.prefs()
        prefs.blocked = [b for b in prefs.blocked if b != name]
        if name not in CATEGORIES:
            prefs.allowed = sorted(set(prefs.allowed) | {name})
        return self.save(prefs)

    def set_lean(self, lean: int) -> Prefs:
        prefs = self.prefs()
        prefs.lean = lean
        return self.save(prefs)

    def set_unknown(self, on: bool) -> Prefs:
        prefs = self.prefs()
        prefs.unknown_sites = on
        return self.save(prefs)

    def _domain(self, host: str) -> str | None:
        """The directory's name for a host, with or without www and for its subdomains."""
        host = host.lower()
        for domain in self.sites:
            bare = domain.removeprefix("www.")
            if host in {domain, bare} or host.endswith(f".{bare}"):
                return domain
        return None

    def level_of(self, host: str, prefs: Prefs | None = None) -> str:
        """How far the provider relies on a site. Their setting wins over the starter level in the directory."""
        prefs = prefs or self.prefs()
        domain = self._domain(host)
        if domain is None:
            return GENERAL
        return prefs.levels.get(domain) or self.sites[domain].get("level", GENERAL)

    def set_level(self, domain: str, level: str) -> Prefs:
        if domain not in self.sites:
            raise NotAllowed(f"There's no site called {domain}.")
        if self.sites[domain]["category"] == "contested":
            raise NotAllowed("Contested sites never count as support, so they don't have a level.")
        if level not in LEVELS:
            raise NotAllowed("A site is either reliable or general.")
        prefs = self.prefs()
        prefs.levels[domain] = level
        return self.save(prefs)

    def is_blocked(self, host: str, prefs: Prefs | None = None) -> bool:
        """The provider's own block. Unlike site_weight, the holistic knob plays no part."""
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

    def site_weight(self, host: str, prefs: Prefs | None = None) -> float:
        """Zero means the site isn't used: blocked, switched off by the knob, or unknown."""
        prefs = prefs or self.prefs()
        host = host.lower()
        domain = next(
            (d for d in self.sites if host in {d, d.removeprefix("www."), f"www.{d.removeprefix('www.')}"}),
            host,
        )
        category = self.category_of(host)
        if domain in prefs.allowed:
            return max(weight(category, prefs.lean), UNKNOWN_WEIGHT)
        if domain in prefs.blocked or category in prefs.blocked:
            return 0.0
        if category == "unknown":
            return UNKNOWN_WEIGHT if prefs.unknown_sites else 0.0
        return weight(category, prefs.lean)

    def source_weight(self, name: str, prefs: Prefs | None = None) -> float:
        prefs = prefs or self.prefs()
        if name in prefs.allowed:
            return 1.0
        category = self.settings.sources()[name].category
        if name in prefs.blocked or category in prefs.blocked:
            return 0.0
        return weight(category, prefs.lean)

    def active_sources(self) -> list[str]:
        prefs = self.prefs()
        return [name for name in self.settings.sources() if self.source_weight(name, prefs) > 0]

    def searchable_sites(self, kind: str) -> list[str]:
        prefs = self.prefs()
        return [
            domain
            for domain, site in self.sites.items()
            if site.get("search") == kind and self.site_weight(domain, prefs) > 0
        ]

    def label(self, host: str) -> str:
        return self.labels[self.category_of(host)]

    def is_allowed_url(self, url: str) -> bool:
        return self.site_weight(urlsplit(url).hostname or "") > 0

    def allowed_site_weights(self) -> dict[str, float]:
        prefs = self.prefs()
        weights = {domain: self.site_weight(domain, prefs) for domain in self.sites}
        return {domain: w for domain, w in weights.items() if w > 0}

    def listing(self) -> dict:
        prefs = self.prefs()
        return {
            "prefs": json.loads(prefs.model_dump_json()),
            "sources": [
                {
                    "name": name,
                    "label": source.label,
                    "category": source.category,
                    "weight": round(self.source_weight(name, prefs), 2),
                }
                for name, source in self.settings.sources().items()
            ],
            "sites": [
                {
                    "name": domain,
                    "label": site["name"],
                    "category": site["category"],
                    "searchable": bool(site.get("search")),
                    "level": None if site["category"] == "contested" else self.level_of(domain, prefs),
                    "level_set": domain in prefs.levels,
                    "weight": round(self.site_weight(domain, prefs), 2),
                }
                for domain, site in self.sites.items()
            ],
        }
