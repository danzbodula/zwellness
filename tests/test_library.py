from conftest import make_epub, make_pdf
from momllm.core.answers import NOT_COVERED, split_safety_note
from momllm.core.library import chunk_text, parse_epub, parse_pdf

HERBAL = [
    "Marshmallow root soothes hot dry irritated tissue as a cold infusion",
    "Valerian root calms a restless mind before sleep",
]


def test_pdf_uses_printed_page_labels(tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, HERBAL, first_label=101)
    _, pages = parse_pdf(path)
    assert [p.label for p in pages] == ["101", "102"]
    assert [p.index for p in pages] == [1, 2]
    assert "Marshmallow" in pages[0].text


def test_pdf_without_labels_falls_back_to_page_number(tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, HERBAL)
    _, pages = parse_pdf(path)
    assert pages[1].label == "2"


def test_epub_cites_sections(tmp_path):
    path = tmp_path / "book.epub"
    make_epub(path, [("Demulcents", HERBAL[0]), ("Nervines", HERBAL[1])])
    title, pages = parse_epub(path)
    assert title == "Fake Herbal"
    assert [p.section for p in pages] == ["Demulcents", "Nervines"]
    assert pages[0].label == ""


def test_chunks_respect_the_size_limit():
    chunks = chunk_text("One sentence here. " * 200, 300)
    assert len(chunks) > 1
    assert all(len(c) <= 300 for c in chunks)


def test_scanned_pdf_is_reported_not_indexed(services, tmp_path):
    path = tmp_path / "scanned.pdf"
    make_pdf(path, ["", "", ""])
    result = services.library.add_book(path)
    assert result["status"] == "failed"
    assert "needs OCR" in result["error"]
    assert services.library.books()[0]["status"] == "failed"


def test_damaged_pdf_is_reported(services, tmp_path):
    path = tmp_path / "damaged.pdf"
    path.write_bytes(b"not a pdf")
    assert services.library.add_book(path)["status"] == "failed"


def test_book_is_only_indexed_once(services, tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, HERBAL)
    assert services.library.add_book(path)["status"] == "indexed"
    assert services.library.add_book(path)["status"] == "already indexed"
    assert len(services.library.books()) == 1


def test_search_finds_the_right_page(services, tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, HERBAL, first_label=50)
    services.library.add_book(path)
    passages, covered = services.library.search("Valerian root restless mind sleep")
    assert covered
    assert passages[0].page == "51"


def test_answer_cites_book_and_page(services, tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, HERBAL, first_label=50)
    services.library.add_book(path)
    result = services.answerer.ask("Valerian root restless mind sleep")
    assert result["covered"]
    assert result["citations"][0]["page"] == "51"
    assert result["answer"] == "A reply [1]."
    assert "a made-up caution about warfarin." in result["safety_note"]
    assert result["notice"] == ""


def test_passages_are_wrapped_as_data(services, models, tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, HERBAL)
    services.library.add_book(path)
    services.answerer.ask("Valerian root restless mind sleep")
    assert "<passage number=" in models.chats[-1][-1]["content"]


def test_uncovered_question_is_labeled_in_code(services, models):
    models.reply = "A general reply."
    result = services.answerer.ask("Zzz qqq xxx")
    assert not result["covered"]
    assert result["notice"] == NOT_COVERED
    assert result["citations"] == []


def test_invented_citation_numbers_are_dropped(services, models, tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, HERBAL)
    services.library.add_book(path)
    models.reply = "Made up [99]."
    result = services.answerer.ask("Valerian root restless mind sleep")
    assert result["citations"] == []
    assert result["uncited"]


def test_saved_page_gets_its_shelf_and_label(services, tmp_path):
    page = tmp_path / "saved.html"
    page.write_text("<html><h1>Quercetin</h1><p>Quercetin stabilizes mast cells in lab studies.</p></html>")
    result = services.library.add_book(page, shelf="Supplements", label="greenmedinfo", url="https://example.org/q")
    assert result["status"] == "indexed"
    passages, _ = services.library.search("Quercetin mast cells")
    assert passages[0].shelf == "Supplements"
    assert passages[0].evidence.startswith("Contested source")


def test_contested_label_reaches_the_citation(services, models, tmp_path):
    page = tmp_path / "saved.txt"
    page.write_text("Quercetin stabilizes mast cells in lab studies, according to this saved page.")
    services.library.add_book(page, shelf="Supplements", label="healthranger")
    result = services.answerer.ask("Quercetin stabilizes mast cells lab studies")
    assert "Contested source" in result["citations"][0]["source"]


def test_safety_note_is_split_from_the_answer():
    answer, note = split_safety_note("The answer.\n\n### Safety and evidence\nInteractions.")
    assert answer == "The answer."
    assert note == "Interactions."


def test_math_formatting_is_removed():
    from momllm.core.answers import plain

    assert plain(r"Insulin of $19 \text{ uIU/mL}$ and $\text{HbA1c}$ of $5.9\%$.") == "Insulin of 19 uIU/mL and HbA1c of 5.9%."
    assert plain("It costs $5 and $10 a bottle") == "It costs $5 and $10 a bottle"


def test_safety_note_drops_dividers_and_repeated_headings():
    text = "Body text.\n\n***\n\n### Safety and Evidence\n\nBerberine interacts.\n\nSafety and evidence"
    assert split_safety_note(text) == ("Body text.", "Berberine interacts.")


def test_a_bracketed_general_label_moves_to_the_front():
    from momllm.core.claims import tidy_general_labels

    text = "- Ashwagandha may help [General knowledge:]\n- Nettle supports iron [2] [General knowledge]"
    assert tidy_general_labels(text) == "- General knowledge: Ashwagandha may help\n- Nettle supports iron [2]"


def test_her_book_outranks_research_that_holds_more_framing_words(services, tmp_path):
    # Culpeper writes "camomile" and never says "actions" or "energetics"; a shelved abstract says all of it.
    herbal = tmp_path / "herbal.txt"
    herbal.write_text("Camomile. It is hot and dry in the first degree, and eases pains of the belly and wind.")
    services.library.add_book(herbal, shelf="Books", label="book")
    for i in range(8):
        abstract = tmp_path / f"abstract-{i}.txt"
        abstract.write_text(f"Study {i}: chamomile herbal actions and energetics in Western herbalism, main findings.")
        services.library.add_book(abstract, shelf="Supplements", label="other")
    found, covered = services.library.search("What are chamomile's main actions and energetics in Western herbalism?")
    assert covered
    assert found[0].shelf == "Books"


def test_an_epub_entry_is_cited_by_its_own_heading(tmp_path):
    from conftest import make_epub
    from momllm.core.library import parse_epub

    book = tmp_path / "herbal.epub"
    make_epub(book, [("Herbs", "</p><h3>BURNET.</h3><p>Burnet is drying.</p><h3>CAMOMILE.</h3><p>Camomile eases wind.")])
    _, pages = parse_epub(book)
    by_heading = {p.section: p.text for p in pages}
    assert "Camomile eases wind" in by_heading["CAMOMILE."]
    assert "Camomile" not in by_heading["BURNET."]


def test_a_book_can_be_taken_off_and_added_again(services, tmp_path):
    page = tmp_path / "herbal.txt"
    page.write_text("Nettle supports iron stores. " * 30)
    services.library.add_book(page)
    assert services.library.remove_book("herbal.txt") == 1
    assert services.library.books() == []
    assert services.library.add_book(page)["status"] == "indexed"
