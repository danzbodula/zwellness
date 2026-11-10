"""Shared fixtures. Tests use fake models and made-up text only."""

import hashlib
import json
import math
import re
import zipfile
from pathlib import Path

import pytest

from momllm.config import Settings, load_settings
from momllm.core.llm import Reading
from momllm.core.research.http import SourceUnavailable
from momllm.core.sites import SiteDirectory
from momllm.core.services import Services, build_services


class FakeModels:
    """Stands in for llama-server. Embeddings are bags of hashed words, so shared words mean similarity."""

    dimensions = 1024

    def __init__(self) -> None:
        self.readings = {
            "first_reader": Reading("Takes sertraline 50 mg daily", [("Takes", 0.99), (" sertraline", 0.3)]),
            "second_reader": Reading("Takes sertraline 500 mg daily"),
        }
        self.reply = "A reply [1].\n\n**Safety and evidence**\n- **Interaction**: a made-up caution about warfarin."
        self.chats: list[list[dict]] = []
        self.tool_lists: list[list[dict]] = []
        self.roles: list[str] = []
        self.scripted_calls: list[dict] = []
        self.web_queries: list[list[str]] = []  # one list per planning call
        self.web_findings: list[dict] = []  # one structured answer per writing call
        self.fail_reader: str | None = None
        self.category: str | None = None
        self.alternatives = ["low histamine diet", "quercetin mast cell"]
        self.lab_reply = json.dumps(
            [
                {"name": "Ferritin", "value": "18", "unit": "ng/mL", "reference_range": "30-300"},
                {"name": "TSH", "value": "2.1", "unit": "mIU/L", "reference_range": "0.4-4.0"},
            ]
        )

    def chat(self, messages, *, max_tokens=1200, temperature=0.4, schema=None, role="chat") -> str:
        self.chats.append(messages)
        self.roles.append(role)
        choice = re.search(r"Reply with exactly one of: ([^,]+)", messages[-1]["content"])
        if choice:
            return self.category or choice.group(1)
        if schema and schema.get("items", {}).get("type") == "object":
            return self.lab_reply
        if schema and "verdict" in (schema.get("properties") or {}):
            return json.dumps(self.web_findings.pop(0) if self.web_findings else {
                "verdict": "definitive", "answer": "A made-up answer [1].", "safety_note": "",
                "missing": "", "title": "A made-up chat",
            })
        if schema and schema.get("minItems") is None and schema.get("items", {}).get("type") == "string":
            return json.dumps(self.web_queries.pop(0) if self.web_queries else ["made-up web query"])
        if schema:
            return json.dumps(self.alternatives)
        return self.reply

    def chat_turn(self, messages, tools) -> dict:
        self.chats.append(messages)
        self.tool_lists.append(tools)
        if self.scripted_calls:
            return {"role": "assistant", "content": "", "tool_calls": [self.scripted_calls.pop(0)]}
        return {"role": "assistant", "content": self.reply}

    def read_image(self, reader: str, image: Path) -> Reading:
        if reader == self.fail_reader:
            raise RuntimeError("reader failed")
        return self.readings[reader]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t.split("Query:")[-1]) for t in texts]

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in re.findall(r"\w+", text.lower()):
            vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % self.dimensions] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]


def make_settings(tmp_path: Path, hardening_passed: bool = True) -> Settings:
    settings = load_settings("dev")
    environment = settings.environment.model_copy(
        update={"data_root": tmp_path, "hardening_passed": hardening_passed}
    )
    # -1 because a new file's timestamp can land just ahead of the clock on Windows.
    pipeline = settings.pipeline.model_copy(update={"stable_seconds": -1, "watch_inbox": False})
    site_index = settings.site_index.model_copy(update={"delay_seconds": 0, "workers": 2})
    return settings.model_copy(update={"environment": environment, "pipeline": pipeline, "site_index": site_index})


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def models() -> FakeModels:
    return FakeModels()


class FakeResponse:
    def __init__(self, body, status_code=200, content_type="application/json") -> None:
        self.status_code = status_code
        self.headers = {"content-type": content_type}
        self._body = body
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self):
        return self._body


class FakeResearchClient:
    """Stands in for the internet. It records every request, so tests can prove what went out."""

    def __init__(self, sites: SiteDirectory) -> None:
        self.sites = sites
        self.requests: list[tuple[str, dict]] = []
        self.fail_hosts: set[str] = set()
        self.pages: dict[str, FakeResponse] = {}

    def search_keys(self) -> dict:
        return {}

    def crawl_delay(self, url: str) -> float:
        return 0.0

    def post(self, url: str, body: dict, headers: dict | None = None) -> FakeResponse:
        self.requests.append((url, body))
        return FakeResponse({})

    def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> FakeResponse:
        for prefix, response in self.pages.items():
            if url.startswith(prefix):
                self.requests.append((url, params or {}))
                return response
        self.requests.append((url, params or {}))
        if any(h in url for h in self.fail_hosts):
            raise SourceUnavailable("The source refused the request (403).")
        if "clinicaltrials.gov" in url:
            return FakeResponse(
                {
                    "studies": [
                        {
                            "protocolSection": {
                                "identificationModule": {"nctId": "NCT0001", "briefTitle": "Quercetin in mast cell disease"},
                                "statusModule": {"overallStatus": "COMPLETED"},
                                "descriptionModule": {"briefSummary": "Mast cell quercetin 500 mg daily was studied in adults."},
                            }
                        }
                    ]
                }
            )
        return FakeResponse({}, status_code=404)


@pytest.fixture
def research(settings: Settings) -> FakeResearchClient:
    return FakeResearchClient(SiteDirectory(settings))


@pytest.fixture
def services(settings: Settings, models: FakeModels, research: FakeResearchClient) -> Services:
    return build_services(settings, models, research)


def drop_scan(settings: Settings, name: str = "Jane Testperson visit.jpg") -> Path:
    settings.inbox.mkdir(parents=True, exist_ok=True)
    path = settings.inbox / name
    path.write_bytes(b"fake image bytes")
    return path


def scan_and_wait(services: Services) -> str:
    drop_scan(services.settings)
    services.pipeline.scan_inbox()
    services.jobs.wait_until_idle()
    return services.store.list()[0].id


def make_pdf(path: Path, pages: list[str], first_label: int | None = None) -> None:
    """Writes a small text PDF by hand, optionally with printed page labels."""
    objects: dict[int, bytes] = {}
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    labels = f" /PageLabels << /Nums [0 << /S /D /St {first_label} >>] >>" if first_label else ""
    objects[1] = f"<< /Type /Catalog /Pages 2 0 R{labels} >>".encode()
    objects[2] = f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode()
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    for i, text in enumerate(pages):
        page_id, content_id = 4 + 2 * i, 5 + 2 * i
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        ).encode()
        stream = f"BT /F1 12 Tf 40 700 Td ({text}) Tj ET".encode()
        objects[content_id] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)

    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n%s\nendobj\n" % (number, objects[number])
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for number in sorted(objects):
        out += b"%010d 00000 n \n" % offsets[number]
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(out)


def make_epub(path: Path, chapters: list[tuple[str, str]], author: str = "") -> None:
    manifest = "".join(
        f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>' for i in range(len(chapters))
    )
    spine = "".join(f'<itemref idref="c{i}"/>' for i in range(len(chapters)))
    creator = f"<dc:creator>{author}</dc:creator>" if author else ""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
            '<rootfile full-path="OEBPS/book.opf"/></rootfiles></container>',
        )
        z.writestr(
            "OEBPS/book.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<metadata><dc:title>Fake Herbal</dc:title>{creator}</metadata><manifest>{manifest}</manifest>"
            f"<spine>{spine}</spine></package>",
        )
        for i, (heading, body) in enumerate(chapters):
            z.writestr(f"OEBPS/c{i}.xhtml", f"<html><body><h1>{heading}</h1><p>{body}</p></body></html>")
