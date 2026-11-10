"""Guards for the hard rules. A failure here means a rule in CLAUDE.md was broken."""

import ast
import importlib.util
import re
from pathlib import Path

import pytest

from momllm.config import ConfigError, load_settings

SRC = Path(__file__).resolve().parents[1] / "src" / "momllm"


def test_no_environment_means_no_start(monkeypatch):
    monkeypatch.delenv("MOMLLM_ENV", raising=False)
    with pytest.raises(ConfigError):
        load_settings()


def test_real_notes_are_off_until_hardening():
    assert load_settings("prod").environment.hardening_passed is False


def test_services_bind_to_localhost_only(tmp_path):
    source = (SRC.parents[1] / "config" / "app.toml").read_text(encoding="utf-8")
    (tmp_path / "app.toml").write_text(source.replace('host = "127.0.0.1"', 'host = "0.0.0.0"'), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings("dev", tmp_path)


def test_placeholder_categories_are_refused_in_production():
    with pytest.raises(ConfigError):
        load_settings("prod").categories()


def test_cli_never_imports_the_backend():
    for path in (SRC / "cli").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            assert not any(n.startswith(("momllm.core", "momllm.api")) for n in names), path


def _imports(path: Path) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
    return names


# The only core modules outside the research package that may reach it. Each is wiring or a research feature and
# holds no notes, labs, chats or corrections. Every other module is checked, so a new one is guarded from its first
# commit: to let one reach research, add it here with the reason, after checking what it holds.
MAY_REACH_RESEARCH = {
    "services": "wires the parts together; hands the research client only to research features",
    "builder": "writes protocols from research she approved",
}
CORE_MODULES = sorted(p.stem for p in (SRC / "core").glob("*.py") if p.stem != "__init__")


def test_the_allow_list_names_real_modules():
    assert set(MAY_REACH_RESEARCH) <= set(CORE_MODULES)


@pytest.mark.parametrize("module", [m for m in CORE_MODULES if m not in MAY_REACH_RESEARCH])
def test_patient_code_has_no_route_to_research(module):
    """Rule 8. Every core module outside the research package is checked unless it is on the allow-list above.
    Checked through imports, so an indirect route fails too."""
    seen: set[str] = set()
    waiting = [f"momllm.core.{module}"]
    while waiting:
        name = waiting.pop()
        if name in seen or not name.startswith("momllm."):
            continue
        seen.add(name)
        path = SRC.parent / (name.replace(".", "/") + ".py")
        if path.exists():
            waiting += _imports(path)
    forbidden = [n for n in seen if n.startswith(("momllm.core.research", "momllm.core.builder"))]
    assert not forbidden, f"{module} reaches {forbidden}"


def test_no_outside_urls_outside_the_research_package():
    allowed = {"http://www.w3.org"}
    for path in SRC.rglob("*.py"):
        if "research" in path.parts:
            continue
        for url in re.findall(r"https?://[^\s\"'{]+", path.read_text(encoding="utf-8")):
            assert any(url.startswith(a) for a in allowed), f"{path}: {url}"


def test_only_the_research_client_may_call_out():
    """httpx calls elsewhere must be local model or API traffic."""
    for path in SRC.rglob("*.py"):
        if "httpx" in _imports(path):
            assert path.name in {"http.py", "llm.py", "main.py"}, path


def test_only_the_adapter_starts_the_web_search_engine():
    """Rule 6's exception: one module runs the engine, and it lives in the research package."""
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "powershell.exe" in text or "QWEN_API_KEY" in text:
            assert path.relative_to(SRC).as_posix() == "core/research/websearch.py", path


def test_every_host_is_a_listed_source():
    settings = load_settings("dev")
    directory = settings.site_directory()
    hosts = {s.host for s in settings.sources().values()} | {e["host"] for e in directory["engines"].values()}
    site_links = {"pubmed.ncbi.nlm.nih.gov", "europepmc.org", "mor.nlm.nih.gov", "dailymed.nlm.nih.gov", "supp.ai"}
    for url in re.findall(r"https://([^/\"'{]+)", (SRC / "core/research/connectors.py").read_text(encoding="utf-8")):
        assert url in hosts or url in site_links or url in directory["sites"], url


def test_every_site_has_a_known_category():
    directory = load_settings("dev").site_directory()
    for domain, site in directory["sites"].items():
        assert site["category"] in directory["labels"], domain


def test_search_keys_live_with_the_secrets():
    """In production that folder sits inside the patient lock, so Claude Code can't read her keys."""
    settings = load_settings("prod")
    assert settings.search_keys_path.is_relative_to(settings.notes_dir)


def test_every_source_has_a_connector():
    from momllm.core.research.connectors import CONNECTORS

    assert set(load_settings("dev").sources()) <= set(CONNECTORS)


def test_crawl_only_starts_from_her_command():
    """No scheduler, timer or startup hook may start a download."""
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "crawler.start(" in text or ".crawl_site(" in text:
            assert path.name in {"app.py", "crawler.py"}, path
    app = (SRC / "api/app.py").read_text(encoding="utf-8")
    assert app.count("crawler.start(") == 1
    assert "lifespan" in app and "crawler" not in app.split("async def lifespan")[1].split("app = FastAPI")[0]


def test_no_auto_approve_exists():
    source = (SRC / "core/research/desk.py").read_text(encoding="utf-8")
    assert "auto" not in source.lower()


def test_runtime_is_started_with_hardened_flags():
    from momllm.core.llm import HARDENED_FLAGS

    assert {"--offline", "--no-webui", "--no-slots"} <= set(HARDENED_FLAGS)


def test_no_telemetry_sdk_is_installed():
    # FastAPI's tracing hooks only export if an OpenTelemetry SDK is present.
    assert importlib.util.find_spec("opentelemetry.sdk") is None
