import pytest

from conftest import FakeResponse
from momllm.core.errors import NotAllowed
from momllm.core.research.crawler import SiteCrawler
from momllm.core.research.http import SourceUnavailable
from momllm.core.site_index import SiteIndex
from momllm.core.terms import query_terms

ARTICLE = "Berberine supports insulin sensitivity and healthy blood sugar. " * 12


@pytest.fixture
def index(services):
    return services.site_index


def add(index, site="chriskresser.com", url="https://chriskresser.com/berberine", title="Berberine and blood sugar", text=ARTICLE):
    index.upsert(site, url, title, "2025-01-01", "2025-01-02T00:00:00", text)


def test_stop_words_are_dropped():
    assert query_terms("How might berberine help insulin resistance?") == ["berberine", "insulin", "resistance"]


def test_search_finds_and_labels_a_passage(index):
    add(index)
    passages, covered = index.search("berberine insulin")
    assert covered
    assert passages[0].title == "Berberine and blood sugar (Chris Kresser)"
    assert passages[0].evidence == "Cached web page · Holistic practitioner source"
    assert passages[0].url == "https://chriskresser.com/berberine"
    assert passages[0].shelf == "Websites"


def test_weak_match_is_not_coverage(index):
    add(index)
    passages, covered = index.search("berberine thyroid adrenal cortisol pregnancy")
    assert passages and not covered


def test_blocked_site_is_never_returned(index, services):
    add(index)
    services.desk.sites.block("chriskresser.com")
    assert index.search("berberine insulin") == ([], False)


def test_knob_switching_holistic_off_hides_holistic_sites(index, services):
    add(index)
    services.desk.sites.set_lean(0)
    assert index.search("berberine insulin")[0] == []


def test_changed_article_replaces_the_old_one(index):
    add(index)
    add(index, title="Berberine updated", text="Berberine now discussed with cinnamon and chromium. " * 10)
    passages, _ = index.search("berberine cinnamon")
    assert all(p.section == "Berberine updated" for p in passages)
    assert index.summary()["pages"] == 1
    assert index.search("insulin sensitivity healthy")[0] == []


def test_one_page_cannot_flood_the_results(index):
    add(index, text=ARTICLE * 20)
    passages, _ = index.search("berberine insulin")
    assert len(passages) <= 2


def test_library_search_includes_the_site_index(services):
    add(services.site_index)
    passages, covered = services.library.search("berberine insulin")
    assert covered
    assert passages[0].shelf == "Websites"


def test_answers_use_the_site_index_without_any_network(services, models, research):
    add(services.site_index)
    models.reply = "Berberine may help [1]."
    result = services.answerer.ask("How might berberine help insulin resistance?")
    assert result["covered"]
    assert result["citations"][0]["url"] == "https://chriskresser.com/berberine"
    assert research.requests == []


class CrawlClient:
    """Serves a fake WordPress site, two pages of posts."""

    def __init__(self, sites, pages=2) -> None:
        self.sites = sites
        self.pages = pages
        self.calls: list[dict] = []
        self.refuse = False

    def crawl_delay(self, url):
        return 0.0

    def get(self, url, params=None, headers=None):
        self.calls.append(params or {})
        if self.refuse:
            raise SourceUnavailable("The source refused the request (403).")
        page = params["page"]
        if page > self.pages:
            raise SourceUnavailable("The source refused the request (400).")
        posts = [
            {
                "link": f"https://{urlhost(url)}/post-{page}-{n}",
                "title": {"rendered": f"Post {page}-{n} on adaptogens"},
                "content": {"rendered": f"<p>{'Ashwagandha and rhodiola support stress resilience. ' * 10}</p>"},
                "date": "2025-03-01T00:00:00",
                "modified": f"2025-03-0{page}T00:00:00",
            }
            for n in range(3)
        ]
        response = FakeResponse(posts)
        response.headers["x-wp-totalpages"] = str(self.pages)
        return response


def urlhost(url):
    return url.split("/")[2]


def crawler_for(services, client):
    return SiteCrawler(services.settings, client, services.site_index)


def test_crawl_reads_every_page_and_indexes_it(services):
    client = CrawlClient(services.desk.sites)
    crawler = crawler_for(services, client)
    crawler.crawl_site("chriskresser.com")
    assert crawler.progress["chriskresser.com"] == {"saved": 6, "status": "done"}
    assert services.site_index.state("chriskresser.com")["pages"] == 6
    assert services.site_index.search("ashwagandha rhodiola")[1]


def test_second_crawl_only_asks_for_changes(services):
    client = CrawlClient(services.desk.sites)
    crawler = crawler_for(services, client)
    crawler.crawl_site("chriskresser.com")
    client.calls.clear()
    crawler.crawl_site("chriskresser.com")
    assert client.calls[0]["modified_after"] == "2025-03-02T00:00:00"


def test_crawl_respects_the_post_limit(services):
    crawler = crawler_for(services, CrawlClient(services.desk.sites, pages=10))
    crawler.crawl_site("chriskresser.com", max_posts=4)
    assert crawler.progress["chriskresser.com"]["saved"] <= 6


def test_refusing_site_is_recorded_not_retried(services):
    client = CrawlClient(services.desk.sites)
    client.refuse = True
    crawler = crawler_for(services, client)
    crawler.crawl_site("chriskresser.com")
    assert len(client.calls) == 1
    assert "refused" in services.site_index.state("chriskresser.com")["status"]


def test_crawl_never_sends_search_words(services):
    client = CrawlClient(services.desk.sites)
    crawler_for(services, client).crawl_site("chriskresser.com")
    assert all("search" not in params for params in client.calls)


def test_blocked_site_cannot_be_crawled(services):
    services.desk.sites.block("chriskresser.com")
    crawler = crawler_for(services, CrawlClient(services.desk.sites))
    with pytest.raises(NotAllowed):
        crawler.start(["chriskresser.com"])


def test_background_crawl_runs_once_at_a_time(services):
    crawler = crawler_for(services, CrawlClient(services.desk.sites))
    crawler.start(["chriskresser.com", "drjockers.com"])
    crawler.wait()
    assert not crawler.running
    assert crawler.status()["saved"] == 12


def test_a_protocol_section_prefers_pages_about_its_topic(index):
    # A page on another condition whose template title holds the section's words, and mentions the topic in passing.
    add(index, url="https://chriskresser.com/thyroid", title="Thyroid Nodules: Root Causes, Labs, and Support Strategies",
        text="Root causes and contributing factors of thyroid nodules include inflammation and insulin resistance.")
    add(index, url="https://chriskresser.com/ir", title="Insulin Resistance: What Drives It",
        text="Insulin resistance has root causes: inflammation, poor sleep and refined carbohydrates.")
    found, _ = index.search("root causes and contributing factors of insulin resistance", about="insulin resistance")
    assert found[0].url == "https://chriskresser.com/ir"
