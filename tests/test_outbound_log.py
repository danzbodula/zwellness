"""REVIEW.md finding 13: every search and page address the web engine sends is written to the outbound log, and she
can see all of them. Made-up queries only."""

import json

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.core.keys import ensure_secret
from momllm.core.research.sent import read_sent
from momllm.core.research.websearch import ModelEndpoint, RunResult, SearchFailed, WebSearch, WebSearchError
from momllm.core.services import build_services
from test_websearch import FakeRunner, page_json


@pytest.fixture
def script(tmp_path):
    path = tmp_path / "engine" / "qwen-websearch.ps1"
    path.parent.mkdir()
    path.write_text("# stand-in", encoding="utf-8")
    return path


def engine(settings, script, runner, **changes) -> WebSearch:
    cfg = settings.websearch.model_copy(update={"script": script, "backend": "brave", "fallbacks": ["tavily"]} | changes)
    return WebSearch(cfg, runner, log_path=settings.research_log)


def lines(settings) -> list[dict]:
    return [json.loads(line) for line in settings.research_log.read_text(encoding="utf-8").splitlines()]


def test_a_search_is_logged_with_its_provider(settings, script):
    found = json.dumps([{"title": "A made-up page", "url": "https://example.org/a", "snippet": ""}])
    engine(settings, script, FakeRunner(RunResult(0, found, ""))).search("mast cell activation herbs")
    (entry,) = lines(settings)
    assert entry["query"] == "mast cell activation herbs" and entry["via"] == "search" and entry["provider"] == "brave"
    assert entry["at"]


def test_a_search_that_fails_is_still_logged_once_for_each_provider_it_reached(settings, script):
    with pytest.raises(SearchFailed):
        engine(settings, script, FakeRunner(RunResult(1, "", "[x] no search results"))).search("mast cell activation herbs")
    assert [(e["query"], e["provider"]) for e in lines(settings)] == [
        ("mast cell activation herbs", "brave"), ("mast cell activation herbs", "tavily"),
    ]  # fmt: skip


def test_a_search_that_timed_out_was_still_sent_and_is_logged(settings, script):
    with pytest.raises(WebSearchError):
        engine(settings, script, FakeRunner(RunResult(1, "", "", timed_out=True)), fallbacks=["brave"]).search("mast cell diet")
    assert [e["query"] for e in lines(settings)] == ["mast cell diet"]


def test_a_page_read_is_logged_by_its_address(settings, script):
    engine(settings, script, FakeRunner(RunResult(0, page_json(), ""))).fetch("https://example.org/post")
    (entry,) = lines(settings)
    assert entry["url"] == "https://example.org/post" and entry["via"] == "fetch" and "query" not in entry


def test_a_web_research_question_is_logged(settings, script):
    answer = json.dumps({"question": "q", "answer": "a", "queries": [], "elapsed": 1, "sources": []})
    web = engine(settings, script, FakeRunner(RunResult(0, answer, "")))
    web.ask("What helps mast cell activation?", "quick", ModelEndpoint("http://127.0.0.1:1", "m", "k"))
    (entry,) = lines(settings)
    assert entry["query"] == "What helps mast cell activation?" and entry["via"] == "ask"


def test_the_engine_check_sends_nothing_and_logs_nothing(settings, script):
    engine(settings, script, FakeRunner(RunResult(0, "[ok] engine", ""))).doctor()
    assert not settings.research_log.exists()


def test_the_app_builds_its_engine_with_the_log(settings, models):
    assert build_services(settings, models).web.engine.log_path == settings.research_log


def test_she_can_see_everything_that_was_sent_newest_first(settings, models, script):
    found = json.dumps([{"title": "A made-up page", "url": "https://example.org/a", "snippet": ""}])
    web = engine(settings, script, FakeRunner(RunResult(0, found, "")))
    web.search("first made-up search")
    web.search("second made-up search")
    assert [e["query"] for e in read_sent(settings.research_log)] == ["second made-up search", "first made-up search"]

    services = build_services(settings, models, web_engine=web)
    client = TestClient(create_app(settings, services))
    headers = {"Authorization": f"Bearer {ensure_secret(settings.api_token_path)}"}
    sent = client.get("/research/sent", headers=headers).json()
    assert [e["query"] for e in sent] == ["second made-up search", "first made-up search"]
