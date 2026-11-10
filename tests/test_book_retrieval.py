"""REVIEW.md finding 4: a question about an herb in one of her books retrieves the herb's own entry, not the recipes
that mention it in passing. A made-up herbal only."""

import sqlite3
from contextlib import closing

import sqlite_vec

from momllm.core.library import Library

from conftest import make_epub

ENTRY = (
    "It is under the influence of Venus. An ointment of the leaves closes wounds, and the decoction stays bleeding. "
    "Yarrow drunk in wine eases cramps, and yarrow bound to the head eases its ache."
)
RECIPES = [
    (
        f"A {name}",
        f"Culpeper gives this {name} for the season. Take a handful of yarrow with honey and boil them together. "
        + "Strain it through a cloth, keep it in a glass close stopped, and take a spoonful morning and evening. " * 4,
    )
    for name in ("syrup for coughs", "plaster for bruises", "wash for sore eyes", "drink for the spring")
]
QUESTION = "What does Culpeper describe yarrow for?"


def herbal(settings, services, chapters, author="Nicholas Culpeper"):
    path = settings.data_root / "herbal.epub"
    make_epub(path, chapters, author=author)
    assert services.library.add_book(path)["status"] == "indexed"


def test_the_herbs_own_entry_comes_first(settings, services):
    herbal(settings, services, [*RECIPES[:2], ("Yarrow", ENTRY), *RECIPES[2:]])
    passages, covered = services.library.search(QUESTION)
    assert covered and passages[0].section == "Yarrow"


def test_an_authors_name_picks_the_book_and_is_not_part_of_the_subject(settings, services):
    herbal(settings, services, [*RECIPES, ("Yarrow", ENTRY)])
    entry = next(p for p in services.library.search(QUESTION)[0] if p.section == "Yarrow")
    assert entry.subject == 1.0  # the entry never says "Culpeper", and holds the whole subject all the same
    assert entry.by_author


def test_a_word_in_no_authors_name_stays_a_subject_word(settings, services):
    herbal(settings, services, [*RECIPES, ("Yarrow", ENTRY)], author="")
    entry = next(p for p in services.library.search(QUESTION)[0] if p.section == "Yarrow")
    assert entry.subject < 1.0 and not entry.by_author


def test_an_entry_is_found_by_its_heading(settings, services):
    """Old herbals name the plant in the heading and say "it" in the text."""
    herbal(settings, services, [("Feverfew", "It is a general strengthener of the womb, and it eases the megrim."), *RECIPES])
    passages, _ = services.library.search("feverfew")
    assert passages and passages[0].section == "Feverfew"


def test_one_book_can_give_more_than_three_entries(settings, services):
    """The cap is per entry, so a long recipe section can't use up a whole book's share."""
    chapters = [(f"Elder {part}", f"The elder {part} is used in spring. Elder {part} cools and dries.") for part in ("bark", "leaves", "flowers", "berries", "root")]
    herbal(settings, services, chapters)
    passages, _ = services.library.search("elder")
    assert len({p.section for p in passages if p.title == "Fake Herbal"}) > 3


def test_headings_are_embedded_with_their_text(settings, services, models, monkeypatch):
    embedded: list[str] = []
    real = models.embed
    monkeypatch.setattr(models, "embed", lambda texts: embedded.extend(texts) or real(texts))
    herbal(settings, services, [("Yarrow", ENTRY)])
    assert any(text.startswith("Yarrow\n") for text in embedded)


def test_an_index_built_before_headings_is_brought_up_to_date(settings, services, models, monkeypatch):
    herbal(settings, services, [("Feverfew", "It is a general strengthener of the womb, and it eases the megrim."), *RECIPES])
    with closing(sqlite3.connect(settings.index_path)) as db, db:  # put the index back as it used to be built
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.execute("drop table chunks_fts")
        db.execute("create virtual table chunks_fts using fts5(text, content='chunks', content_rowid='id')")
        db.execute("insert into chunks_fts(chunks_fts) values('rebuild')")
        db.execute("update books set author = ''")
        db.execute("pragma user_version = 0")
    library = Library(settings, models)
    assert library.search("feverfew")[0][0].section == "Feverfew"  # keywords are rebuilt when the library opens
    assert library.needs_reindex()

    embedded: list[str] = []
    real = models.embed
    monkeypatch.setattr(models, "embed", lambda texts: embedded.extend(texts) or real(texts))
    result = library.reindex()
    assert result == {"books": 1, "chunks": 5}
    assert any(text.startswith("Feverfew\n") for text in embedded)
    assert not library.needs_reindex()
    assert library.search(QUESTION)[0][0].by_author  # the author was read again from the book's own file


def test_reindex_is_reachable_through_the_api(settings, services):
    from fastapi.testclient import TestClient

    from momllm.api.app import create_app

    herbal(settings, services, [("Yarrow", ENTRY)])
    with TestClient(create_app(settings, services)) as client:
        client.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        job = client.post("/books/reindex").json()
        services.jobs.wait_until_idle()
        assert client.get(f"/jobs/{job['id']}").json()["result"] == {"books": 1, "chunks": 1}
        assert client.get("/status").json()["sources"]["needs_reindex"] is False
