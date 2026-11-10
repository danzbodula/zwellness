"""REVIEW.md finding 10: her site settings hold in Search. A blocked site's subdomains are blocked with it, unlisted
sites can be blocked, and the "Use unlisted sites" switch says what Search does. Made-up pages only."""

from momllm.core.research.web_answer import WebAnswerer
from momllm.core.sites import SiteDirectory
from test_web_answer import FakeEngine, finding, hit

SUB = "https://articles.chriskresser.com/made-up"
UNLISTED = "https://unlisted.example/made-up"
PAGE = "A made-up page about magnesium. " * 20


def search(settings, models, sites, urls):
    engine = FakeEngine({url: PAGE for url in urls})
    engine.results = {"a question": [hit(url, "A made-up magnesium page") for url in urls]}
    models.web_queries = [["a question"]]
    models.web_findings = [finding("definitive", "A direct answer [1].")]
    WebAnswerer(settings, engine, sites, models).answer("a made-up magnesium question")
    return engine.fetches


def test_a_blocked_sites_subdomain_is_blocked_with_it(settings, models):
    sites = SiteDirectory(settings)
    assert sites.site_weight("articles.chriskresser.com") > 0
    sites.block("chriskresser.com")
    assert sites.site_weight("articles.chriskresser.com") == 0
    assert sites.site_weight("www.chriskresser.com") == 0
    assert search(settings, models, sites, [SUB]) == []


def test_an_allowed_site_in_a_blocked_category_keeps_its_subdomains(settings):
    sites = SiteDirectory(settings)
    sites.block("holistic")
    sites.allow("chriskresser.com")
    assert sites.site_weight("articles.chriskresser.com") > 0


def test_unlisted_sites_can_be_blocked_and_allowed_again(settings, models):
    sites = SiteDirectory(settings)
    sites.block("unknown")
    assert search(settings, models, sites, [UNLISTED]) == []
    prefs = sites.allow("unknown")
    assert "unknown" not in prefs.blocked and "unknown" not in prefs.allowed
    assert search(settings, models, sites, [UNLISTED]) == [UNLISTED]


def test_the_unlisted_sites_switch_is_what_search_does(settings, models):
    sites = SiteDirectory(settings)
    assert sites.listing()["prefs"]["unknown_sites"] is True  # as shipped, Search reads unlisted sites, and says so
    sites.set_unknown(False)
    assert sites.listing()["prefs"]["unknown_sites"] is False
    assert search(settings, models, sites, [UNLISTED]) == []
    sites.set_unknown(True)
    assert sites.listing()["prefs"]["unknown_sites"] is True
    assert search(settings, models, sites, [UNLISTED]) == [UNLISTED]
