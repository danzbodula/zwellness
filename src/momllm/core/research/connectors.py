"""One function per source. Each takes a topic and returns findings ready for a shelf."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from xml.etree import ElementTree

from momllm.core.research.http import ResearchClient, SourceUnavailable


@dataclass
class Finding:
    title: str
    url: str
    text: str
    year: str = ""


class _Stripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"p", "li", "h1", "h2", "h3", "h4", "tr", "div"}:
            self.parts.append("\n\n")


def strip_html(text: str) -> str:
    stripper = _Stripper()
    stripper.feed(text)
    return "".join(stripper.parts).strip()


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
    "clinicaltrials": clinicaltrials,
    "pubmed": pubmed,
    "europepmc": europepmc,
    "nih_ods": nih_ods,
    "rxnorm": rxnorm,
    "openfda": openfda,
    "suppai": suppai,
}
