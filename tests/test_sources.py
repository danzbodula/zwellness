import httpx
import pytest

from conftest import FakeResponse
from momllm.core.errors import NotAllowed
from momllm.core.research.connectors import holistic_sites, web
from momllm.core.research.http import ResearchClient, SourceUnavailable
from momllm.core.research.sites import SiteDirectory, weight


@pytest.fixture
def sites(settings):
    return SiteDirectory(settings)


def test_default_lean_is_holistic_first(sites):
    assert sites.prefs().lean == 7
    assert sites.site_weight("chriskresser.com") > sites.site_weight("www.mayoclinic.org") > 0


@pytest.mark.parametrize(
    "lean, holistic, conventional", [(0, 0.0, 1.0), (5, 0.5, 0.5), (10, 1.0, 0.0)]
)
def test_knob_moves_the_weights(lean, holistic, conventional):
    assert weight("holistic", lean) == holistic
    assert weight("conventional", lean) == conventional
    assert weight("research", lean) > 0


def test_knob_at_ten_switches_conventional_off(sites):
    sites.set_lean(10)
    assert sites.site_weight("www.mayoclinic.org") == 0
    assert "wikipedia" not in sites.active_sources()
    assert "holistic_sites" in sites.active_sources()


def test_knob_at_zero_switches_holistic_off(sites):
    sites.set_lean(0)
    assert "holistic_sites" not in sites.active_sources()
    assert sites.searchable_sites("wordpress") == []


def test_knob_is_limited_to_ten(sites):
    with pytest.raises(NotAllowed):
        sites.set_lean(11)


def test_block_a_site(sites):
    sites.block("chriskresser.com")
    assert sites.site_weight("chriskresser.com") == 0
    assert "chriskresser.com" not in sites.searchable_sites("wordpress")


def test_block_a_whole_category_then_allow_one_site(sites):
    sites.block("contested")
    assert sites.site_weight("greenmedinfo.com") == 0
    sites.allow("greenmedinfo.com")
    assert sites.site_weight("greenmedinfo.com") > 0
    assert sites.site_weight("www.mercola.com") == 0


def test_block_a_research_source(sites):
    sites.block("pubmed")
    assert "pubmed" not in sites.active_sources()


def test_unknown_names_are_refused(sites):
    with pytest.raises(NotAllowed):
        sites.block("not-a-real-site.example")


def test_settings_survive_a_restart(settings, sites):
    sites.set_lean(3)
    sites.block("wellnessmama.com")
    again = SiteDirectory(settings)
    assert again.prefs().lean == 3
    assert again.site_weight("wellnessmama.com") == 0


def test_unknown_websites_are_off_until_switched_on(sites):
    assert sites.site_weight("random-blog.example") == 0
    sites.set_unknown(True)
    assert sites.site_weight("random-blog.example") > 0


def test_contested_sites_get_the_warning_label(sites):
    assert sites.label("greenmedinfo.com").startswith("Contested source")
    assert sites.label("chriskresser.com") == "Holistic practitioner source"


def test_switched_off_source_cannot_be_proposed(services):
    services.desk.sites.block("pubmed")
    with pytest.raises(NotAllowed):
        services.desk.propose("mast cell", ["pubmed"])
    assert "pubmed" not in services.desk.propose("mast cell")["sources"]


def test_source_switched_off_after_approval_is_skipped(services, research):
    proposal = services.desk.propose("mast cell", ["clinicaltrials"])
    services.desk.claim(proposal["id"])
    services.desk.sites.block("clinicaltrials")
    done = services.desk.run(proposal["id"])
    assert done["results"]["clinicaltrials"]["status"] == "unavailable"
    assert research.requests == []


def wordpress_pages(research, domain="chriskresser.com"):
    post_url = f"https://{domain}/wp-json/wp/v2/posts/7"
    research.pages[f"https://{domain}/wp-json/wp/v2/search"] = FakeResponse(
        [{"title": "Mast cells", "url": f"https://{domain}/mast", "_links": {"self": [{"href": post_url}]}}]
    )
    research.pages[post_url] = FakeResponse(
        {
            "title": {"rendered": "Mast cells and diet"},
            "link": f"https://{domain}/mast",
            "date": "2025-04-01",
            "content": {"rendered": "<p>" + "A low histamine diet can help some people. " * 20 + "</p><script>x()</script>"},
        }
    )


def test_holistic_site_search_reads_posts_and_labels_them(research):
    wordpress_pages(research)
    findings = holistic_sites(research, "mast cell", 5)
    assert findings[0].site == "Chris Kresser"
    assert findings[0].evidence == "Holistic practitioner source"
    assert "x()" not in findings[0].text
    assert findings[0].year == "2025"


def test_blocked_site_is_never_contacted(research):
    research.sites.block("chriskresser.com")
    wordpress_pages(research)
    holistic_sites(research, "mast cell", 5)
    assert not any("chriskresser.com" in url for url, _ in research.requests)


def test_post_link_on_another_host_is_ignored(research):
    research.pages["https://chriskresser.com/wp-json/wp/v2/search"] = FakeResponse(
        [{"title": "x", "_links": {"self": [{"href": "https://elsewhere.example/wp-json/wp/v2/posts/1"}]}}]
    )
    assert holistic_sites(research, "mast cell", 5) == []


def test_web_search_without_a_key_is_reported(research):
    with pytest.raises(SourceUnavailable):
        web(research, "mast cell", 5)


def test_web_results_are_filtered_and_ranked_by_her_settings(research, monkeypatch):
    results = [
        ("Mayo", "https://www.mayoclinic.org/a"),
        ("Unknown", "https://random-blog.example/a"),
        ("Kresser", "https://chriskresser.com/a"),
    ]
    monkeypatch.setattr("momllm.core.research.connectors._engine_results", lambda c, q, n: results)
    page = FakeResponse("<html><p>" + "Useful text about mast cells. " * 30 + "</p></html>", content_type="text/html")
    research.pages["https://"] = page
    findings = web(research, "mast cell", 5)
    assert [f.site for f in findings] == ["Chris Kresser", "Mayo Clinic"]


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


def test_only_search_engines_get_posts(settings):
    with pytest.raises(SourceUnavailable):
        ResearchClient(settings).post("https://chriskresser.com/a", {})


def test_sources_endpoint_turns_the_knob(services, settings):
    from fastapi.testclient import TestClient

    from momllm.api.app import create_app

    with TestClient(create_app(settings, services)) as c:
        c.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        listing = c.put("/sources", json={"lean": 10}).json()
        assert listing["prefs"]["lean"] == 10
        wiki = next(s for s in listing["sources"] if s["name"] == "wikipedia")
        assert wiki["weight"] == 0
        assert c.put("/sources", json={"lean": 42}).status_code == 409
