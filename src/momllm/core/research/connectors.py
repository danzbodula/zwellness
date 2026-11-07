"""One function per source. Each takes a topic and returns findings ready for a shelf."""

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlsplit
from xml.etree import ElementTree

from momllm.core.research.http import ResearchClient, SourceUnavailable

MAX_PAGE_CHARS = 40_000
MIN_PAGE_CHARS = 300
SITE_WORKERS = 6
PER_SITE = 2


@dataclass
class Finding:
    title: str
    url: str
    text: str
    year: str = ""
    site: str = ""  # set for websites, so each page gets its own label
    evidence: str = ""
    rank: float = 0.0


class _Stripper(HTMLParser):
    SKIP = {"script", "style", "nav", "footer", "header", "form", "aside", "noscript"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self.SKIP:
            self._skipping += 1

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skipping:
            self._skipping -= 1
        if tag in {"p", "li", "h1", "h2", "h3", "h4", "tr", "div"}:
            self.parts.append("\n\n")


def strip_html(text: str) -> str:
    stripper = _Stripper()
    stripper.feed(text)
    return re.sub(r"\n{3,}", "\n\n", "".join(stripper.parts)).strip()


def _labeled(client: ResearchClient, finding: Finding) -> Finding:
    host = urlsplit(finding.url).hostname or ""
    finding.site = client.sites.site_name(host)
    finding.evidence = client.sites.label(host)
    finding.rank = client.sites.site_weight(host)
    return finding


def _wordpress_site(client: ResearchClient, domain: str, query: str) -> list[Finding]:
    """Uses the site's own public search API, then reads each post through the same API."""
    hits = client.get(
        f"https://{domain}/wp-json/wp/v2/search", {"search": query, "per_page": PER_SITE, "type": "post"}
    ).json()
    findings = []
    for hit in hits if isinstance(hits, list) else []:
        link = (hit.get("_links", {}).get("self") or [{}])[0].get("href", "")
        if urlsplit(link).hostname != urlsplit(f"https://{domain}").hostname:
            continue
        try:
            post = client.get(link, {"_fields": "title,content,link,date"}).json()
        except (SourceUnavailable, ValueError):
            continue
        text = strip_html(post.get("content", {}).get("rendered", ""))[:MAX_PAGE_CHARS]
        if len(text) >= MIN_PAGE_CHARS:
            findings.append(
                _labeled(
                    client,
                    Finding(
                        title=strip_html(post.get("title", {}).get("rendered", "")) or hit.get("title", ""),
                        url=post.get("link") or hit.get("url", ""),
                        text=text,
                        year=str(post.get("date", ""))[:4],
                    ),
                )
            )
    return findings


def holistic_sites(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    """Searches every holistic site her settings allow. Sites that refuse are skipped."""
    domains = client.sites.searchable_sites("wordpress")

    def one(domain: str) -> list[Finding]:
        try:
            return _wordpress_site(client, domain, query)
        except (SourceUnavailable, ValueError):
            return []

    with ThreadPoolExecutor(SITE_WORKERS) as pool:
        found = [f for batch in pool.map(one, domains) for f in batch]
    return sorted(found, key=lambda f: f.rank, reverse=True)[: limit * 3]


def wikipedia(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    base = "https://en.wikipedia.org/w/api.php"
    titles = [
        hit["title"]
        for hit in client.get(
            base, {"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": min(limit, 3)}
        ).json().get("query", {}).get("search", [])
    ]
    findings = []
    for title in titles:
        pages = client.get(
            base,
            {"action": "query", "prop": "extracts", "explaintext": 1, "titles": title, "format": "json"},
        ).json().get("query", {}).get("pages", {})
        for page in pages.values():
            text = page.get("extract", "")[:MAX_PAGE_CHARS]
            if len(text) >= MIN_PAGE_CHARS:
                url = f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
                findings.append(Finding(title=title, url=url, text=text))
    return findings


def _engine_results(client: ResearchClient, query: str, limit: int) -> list[tuple[str, str]]:
    """Asks whichever engine she has a key for. Returns (title, url) pairs."""
    keys = client.search_keys()
    if "tavily" in keys:
        data = client.post(
            "https://api.tavily.com/search",
            {"query": query, "max_results": limit * 3},
            {"Authorization": f"Bearer {keys['tavily']}"},
        ).json()
        return [(r.get("title", ""), r.get("url", "")) for r in data.get("results", [])]
    if "brave" in keys:
        data = client.get(
            "https://api.search.brave.com/res/v1/web/search",
            {"q": query, "count": limit * 3},
            {"X-Subscription-Token": keys["brave"]},
        ).json()
        return [(r.get("title", ""), r.get("url", "")) for r in data.get("web", {}).get("results", [])]
    if "marginalia" in keys:
        data = client.get(
            "https://api2.marginalia-search.com/search",
            {"query": query, "count": limit * 3},
            {"API-Key": keys["marginalia"]},
        ).json()
        return [(r.get("title", ""), r.get("url", "")) for r in data.get("results", [])]
    raise SourceUnavailable("No web search key is set up yet. The README explains how to add one.")


def web(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    """Searches the whole web, then reads only pages from sites her settings allow, best-ranked first."""
    allowed = [(t, u) for t, u in _engine_results(client, query, limit) if u and client.sites.is_allowed_url(u)]
    allowed.sort(key=lambda pair: client.sites.site_weight(urlsplit(pair[1]).hostname or ""), reverse=True)
    findings = []
    for title, url in allowed[: limit * 2]:
        try:
            response = client.get(url)
        except SourceUnavailable:
            continue
        if "html" not in response.headers.get("content-type", ""):
            continue
        text = strip_html(response.text)[:MAX_PAGE_CHARS]
        if len(text) >= MIN_PAGE_CHARS:
            findings.append(_labeled(client, Finding(title=strip_html(title) or url, url=url, text=text)))
    return findings[:limit]


def clinicaltrials(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    data = client.get(
        "https://clinicaltrials.gov/api/v2/studies", {"query.term": query, "pageSize": limit}
    ).json()
    findings = []
    for study in data.get("studies", []):
        section = study["protocolSection"]
        nct = section["identificationModule"]["nctId"]
        summary = section.get("descriptionModule", {}).get("briefSummary", "")
        status = section.get("statusModule", {}).get("overallStatus", "")
        if summary:
            findings.append(
                Finding(
                    title=section["identificationModule"].get("briefTitle", nct),
                    url=f"https://clinicaltrials.gov/study/{nct}",
                    text=f"Trial status: {status}.\n\n{summary}",
                )
            )
    return findings


def pubmed(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    found = client.get(
        f"{base}/esearch.fcgi",
        {"db": "pubmed", "term": query, "retmode": "json", "retmax": limit, "sort": "relevance", "tool": "momllm"},
    ).json()
    ids = found.get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []
    xml = client.get(
        f"{base}/efetch.fcgi", {"db": "pubmed", "id": ",".join(ids), "retmode": "xml", "tool": "momllm"}
    ).text
    findings = []
    for article in ElementTree.fromstring(xml).iter("PubmedArticle"):
        abstract = "\n\n".join("".join(a.itertext()) for a in article.iter("AbstractText"))
        if not abstract:
            continue
        pmid = article.findtext(".//PMID", "")
        title = "".join(next(article.iter("ArticleTitle")).itertext())
        findings.append(
            Finding(
                title=title,
                url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                text=abstract,
                year=article.findtext(".//PubDate/Year", ""),
            )
        )
    return findings


def europepmc(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    data = client.get(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        {"query": query, "format": "json", "resultType": "core", "pageSize": limit},
    ).json()
    findings = []
    for item in data.get("resultList", {}).get("result", []):
        abstract = strip_html(item.get("abstractText", ""))
        if abstract:
            findings.append(
                Finding(
                    title=strip_html(item.get("title", "Untitled")),
                    url=f"https://europepmc.org/article/{item.get('source')}/{item.get('id')}",
                    text=abstract,
                    year=str(item.get("pubYear", "")),
                )
            )
    return findings


def nih_ods(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    """Fact sheets are found by name, so 'vitamin b12' becomes VitaminB12."""
    name = "".join(w[:1].upper() + w[1:] for w in query.split())
    response = client.get(
        "https://ods.od.nih.gov/api/",
        {"resourcename": name, "readinglevel": "Health Professional", "outputformat": "XML"},
    )
    if response.status_code == 404:
        return []
    if "xml" not in response.headers.get("content-type", ""):
        raise SourceUnavailable("The source returned a challenge page instead of data.")
    try:
        root = ElementTree.fromstring(response.text.lstrip("﻿"))
    except ElementTree.ParseError:
        return []
    content = root.findtext("{*}Content") or ""
    if not content:
        return []
    return [
        Finding(
            title=root.findtext("{*}Title") or name,
            url=root.findtext("{*}URL") or f"https://ods.od.nih.gov/factsheets/{name}-HealthProfessional/",
            text=strip_html(content),
            year=(root.findtext("{*}Reviewed") or "")[:4],
        )
    ]


def rxnorm(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    data = client.get("https://rxnav.nlm.nih.gov/REST/rxcui.json", {"name": query, "search": 2}).json()
    ids = data.get("idGroup", {}).get("rxnormId", [])
    return [
        Finding(
            title=f"{query} (RxNorm)",
            url=f"https://mor.nlm.nih.gov/RxNav/search?searchBy=RXCUI&searchTerm={rxcui}",
            text=f"{query} is listed in RxNorm with concept number {rxcui}.",
        )
        for rxcui in ids[:limit]
    ]


def openfda(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    term = re.sub(r"[^A-Za-z0-9 -]", "", query)
    response = client.get(
        "https://api.fda.gov/drug/label.json",
        {"search": f'openfda.generic_name:"{term}"', "limit": min(limit, 2)},
    )
    if response.status_code == 404:
        return []
    findings = []
    for label in response.json().get("results", []):
        sections = {
            "Boxed warning": label.get("boxed_warning"),
            "Contraindications": label.get("contraindications"),
            "Drug interactions": label.get("drug_interactions"),
            "Warnings": label.get("warnings"),
        }
        text = "\n\n".join(f"{name}: {' '.join(v)}" for name, v in sections.items() if v)
        if text:
            names = label.get("openfda", {}).get("generic_name", [term])
            set_id = label.get("set_id", "")
            findings.append(
                Finding(
                    title=f"{names[0].title()} drug label",
                    url=f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={set_id}",
                    text=text,
                )
            )
    return findings


def suppai(client: ResearchClient, query: str, limit: int) -> list[Finding]:
    data = client.get("https://supp.ai/api/agent/search", {"q": query}).json()
    findings = []
    for agent in data.get("results", [])[:limit]:
        definition = agent.get("definition") or ""
        count = agent.get("interacts_with_count", 0)
        if definition:
            findings.append(
                Finding(
                    title=f"{agent.get('preferred_name', query)} (supp.ai)",
                    url=f"https://supp.ai/a/{agent.get('slug', '')}/{agent.get('cui', '')}",
                    text=f"{definition}\n\nsupp.ai lists {count} possible interactions for this agent.",
                )
            )
    return findings


CONNECTORS: dict[str, Callable[[ResearchClient, str, int], list[Finding]]] = {
    "holistic_sites": holistic_sites,
    "wikipedia": wikipedia,
    "web": web,
    "clinicaltrials": clinicaltrials,
    "pubmed": pubmed,
    "europepmc": europepmc,
    "nih_ods": nih_ods,
    "rxnorm": rxnorm,
    "openfda": openfda,
    "suppai": suppai,
}
