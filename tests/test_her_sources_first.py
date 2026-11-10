"""D35, "her sources first": a downloaded site article ranks below her books and the pages she saved herself, and is
labelled as a cached web page. Made-up books and articles only."""

from conftest import make_epub

ARTICLE = "Zorblatt root soothes the gut lining and calms irritation. " * 12
ENTRY = "Zorblatt root is a made-up demulcent, used for an irritated gut and a dry cough. " * 8
OTHER = "Quuxley bark is a made-up astringent, used for loose stools and weeping skin. " * 10 + "Some confuse it with zorblatt."
QUESTION = "What is zorblatt root used for?"


def book(settings, services, chapters):
    path = settings.data_root / "herbal.epub"
    make_epub(path, chapters)
    assert services.library.add_book(path)["status"] == "indexed"


def article(services, title="Zorblatt root: what it is used for", text=ARTICLE):
    services.site_index.upsert("chriskresser.com", "https://chriskresser.com/zorblatt", title, "2025-01-01", "2025-01-02T00:00:00", text)


def test_a_site_article_is_labelled_as_a_cached_web_page(services):
    article(services)
    passages, _ = services.library.search(QUESTION)
    assert passages[0].cached is True
    assert passages[0].evidence == "Cached web page · Holistic practitioner source"


def test_her_book_comes_before_a_site_article_on_the_same_subject(settings, services):
    article(services)  # its title holds the whole question, so on score alone it would lead
    book(settings, services, [("Zorblatt", ENTRY)])
    passages, covered = services.library.search(QUESTION)
    assert covered
    assert [p.cached for p in passages[:2]] == [False, True]
    assert passages[0].shelf == "Books"


def test_a_page_she_saved_comes_before_a_site_article(services):
    article(services)
    services.library.add_web_page(
        "saved.md", "A made-up page about zorblatt root", ENTRY, shelf="Websites", source="A made-up site",
        evidence="Unrated website", url="https://unlisted.example/zorblatt",
    )  # fmt: skip
    passages, _ = services.library.search(QUESTION)
    assert passages[0].url == "https://unlisted.example/zorblatt" and passages[0].cached is False
    assert passages[1].cached is True


def test_a_book_passage_that_is_not_about_the_subject_does_not_lead(settings, services):
    article(services)
    book(settings, services, [("Quuxley", OTHER)])
    passages, _ = services.library.search(QUESTION)
    assert passages[0].cached is True  # the article is about zorblatt root; the book's entry names it once
