"""Her source settings are a block list (D35): a site is used unless she blocked it or its category. There is no
holistic lean, and no research API to switch on or off."""

import httpx
import pytest

from momllm.core.errors import NotAllowed
from momllm.core.research.http import ResearchClient, SourceUnavailable
from momllm.core.sites import Prefs, SiteDirectory


@pytest.fixture
def sites(settings):
    return SiteDirectory(settings)


def test_every_listed_site_is_used_until_she_blocks_it(sites):
    assert sites.is_used("chriskresser.com") and sites.is_used("www.mayoclinic.org")
    assert sites.allowed_sites() == set(sites.sites)


def test_there_is_no_lean(sites):
    assert "lean" not in Prefs.model_fields
    assert not hasattr(sites, "set_lean") and not hasattr(sites, "site_weight")


def test_settings_saved_with_a_lean_still_open(settings, sites):
    """Her file from before the lean was dropped: the blocks hold and the lean is ignored."""
    path = settings.source_prefs_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"lean": 0, "blocked": ["wellnessmama.com"], "allowed": [], "unknown_sites": false}', encoding="utf-8")
    assert not sites.is_used("wellnessmama.com")
    assert sites.is_used("chriskresser.com")  # a lean of 0 once switched every holistic site off


def test_block_a_site(sites):
    sites.block("chriskresser.com")
    assert not sites.is_used("chriskresser.com")
    assert "chriskresser.com" not in sites.searchable_sites("wordpress")
    assert "chriskresser.com" not in sites.allowed_sites()


def test_block_a_whole_category_then_allow_one_site(sites):
    sites.block("contested")
    assert not sites.is_used("greenmedinfo.com")
    sites.allow("greenmedinfo.com")
    assert sites.is_used("greenmedinfo.com")
    assert not sites.is_used("www.mercola.com")


def test_unknown_names_are_refused(sites):
    with pytest.raises(NotAllowed):
        sites.block("not-a-real-site.example")
    with pytest.raises(NotAllowed):
        sites.block("pubmed")  # the research APIs went with the desk; only sites and categories can be blocked


def test_settings_survive_a_restart(settings, sites):
    sites.block("wellnessmama.com")
    assert not SiteDirectory(settings).is_used("wellnessmama.com")


def test_unknown_websites_are_off_until_switched_on(sites):
    assert not sites.is_used("random-blog.example")
    sites.set_unknown(True)
    assert sites.is_used("random-blog.example")


def test_contested_sites_get_the_warning_label(sites):
    assert sites.label("greenmedinfo.com").startswith("Contested source")
    assert sites.label("chriskresser.com") == "Holistic practitioner source"


class FakeHttpx:
    def __init__(self, robots: str = "", status: int = 200) -> None:
        self.robots = robots
        self.status = status
        self.calls: list[str] = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        request = httpx.Request("GET", url)
        if url.endswith("/robots.txt"):
            return httpx.Response(self.status, text=self.robots, request=request)
        return httpx.Response(200, json=[], request=request)


def test_robots_txt_is_respected(settings, monkeypatch):
    fake = FakeHttpx(robots="User-agent: *\nDisallow: /wp-json/")
    monkeypatch.setattr("momllm.core.research.http.httpx.get", fake.get)
    client = ResearchClient(settings)
    with pytest.raises(SourceUnavailable):
        client.get("https://chriskresser.com/wp-json/wp/v2/search")
    assert fake.calls == ["https://chriskresser.com/robots.txt"]


def test_site_that_refuses_robots_is_treated_as_closed(settings, monkeypatch):
    monkeypatch.setattr("momllm.core.research.http.httpx.get", FakeHttpx(status=403).get)
    with pytest.raises(SourceUnavailable):
        ResearchClient(settings).get("https://chriskresser.com/wp-json/wp/v2/search")


def test_blocked_site_is_never_contacted(settings, monkeypatch):
    fake = FakeHttpx()
    monkeypatch.setattr("momllm.core.research.http.httpx.get", fake.get)
    sites = SiteDirectory(settings)
    sites.block("chriskresser.com")
    with pytest.raises(SourceUnavailable):
        ResearchClient(settings, sites).get("https://chriskresser.com/wp-json/wp/v2/posts")
    assert fake.calls == []


def test_only_https_is_used(settings):
    with pytest.raises(SourceUnavailable):
        ResearchClient(settings).get("http://chriskresser.com/a")


def test_redirect_to_a_blocked_site_is_refused(settings, monkeypatch):
    def get(url, **kwargs):
        request = httpx.Request("GET", url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, text="", request=request)
        return httpx.Response(302, headers={"location": "https://greenmedinfo.com/x"}, request=request)

    monkeypatch.setattr("momllm.core.research.http.httpx.get", get)
    sites = SiteDirectory(settings)
    sites.block("contested")
    with pytest.raises(SourceUnavailable):
        ResearchClient(settings, sites).get("https://chriskresser.com/a")


def test_sources_endpoint_blocks_and_allows(services, settings):
    from fastapi.testclient import TestClient

    from momllm.api.app import create_app

    with TestClient(create_app(settings, services)) as c:
        c.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        listing = c.put("/sources", json={"block": "www.mayoclinic.org"}).json()
        assert "lean" not in listing["prefs"] and "sources" not in listing
        mayo = next(s for s in listing["sites"] if s["name"] == "www.mayoclinic.org")
        assert mayo["used"] is False
        listing = c.put("/sources", json={"allow": "www.mayoclinic.org"}).json()
        assert next(s for s in listing["sites"] if s["name"] == "www.mayoclinic.org")["used"] is True
        assert c.put("/sources", json={"block": "pubmed"}).status_code == 409
