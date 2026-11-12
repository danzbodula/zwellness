"""The one client that downloads site articles. The approve-each-query desk and its research APIs are retired
(D35): Search is the only thing that sends words to the web, and its tests are in test_search_*.py."""

import pytest

from momllm.core.research.http import ResearchClient, SourceUnavailable


def test_unknown_host_is_refused(settings):
    with pytest.raises(SourceUnavailable):
        ResearchClient(settings).get("https://example.com/anything")


def test_the_client_cannot_send_a_search(settings):
    """It downloads articles from listed sites. It has no way to post a query to a search engine."""
    assert not hasattr(ResearchClient(settings), "post")


def test_the_desk_and_its_research_apis_are_gone():
    import importlib.util

    for module in ("desk", "connectors"):
        assert importlib.util.find_spec(f"momllm.core.research.{module}") is None
