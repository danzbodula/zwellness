"""Ranking and coverage by weighted question words: made-up topics aren't covered, the subject outweighs framing
words, other spellings are found, and her shelves win ties with site articles."""

from momllm.config import TermSettings
from momllm.core.terms import Terms


def site(services, title, text, url):
    services.site_index.upsert("chriskresser.com", url, title, "2025-01-01", "2025-01-02T00:00:00", text)


def book(services, tmp_path, name, text, shelf="Books"):
    path = tmp_path / f"{name}.md"
    path.write_text(f"# {name}\n\n{text}", encoding="utf-8")
    services.library.add_book(path, shelf)


def test_rare_words_weigh_more():
    terms = Terms("glorbleaf tonic")
    terms.weigh(lambda q: 0 if "glorb" in q else 500, total=1000)
    assert terms.weights["glorbleaf"] > 3 * terms.weights["tonic"]
    assert terms.share("a tonic for the liver") < 0.3


def test_framing_words_count_for_less():
    config = TermSettings(framing={"actions"}, framing_weight=0.25)
    terms = Terms("chamomile actions", config)
    assert terms.share("chamomile calms") == 0.8


def test_short_words_must_match_whole():
    terms = Terms("sage")
    assert terms.share("the usual dosage") == 0
    assert terms.share("garden sage leaves") == 1


def test_other_spellings_are_found():
    terms = Terms("chamomile", TermSettings(spellings={"chamomile": ["camomile"]}))
    assert terms.share("Camomile is a common herb") == 1
    assert '"camomil"*' in terms.match()


def test_made_up_topic_is_not_covered_by_common_words(services):
    site(services, "Tonics in the herbal tradition", "Teachers in every tradition teach about the bitter tonic. " * 10,
         "https://chriskresser.com/tonics")
    passages, covered = services.library.search("What does the Velnarian tradition teach about glorbleaf tonic?")
    assert passages and not covered


def test_subject_outranks_framing_words(services):
    site(services, "Herbal terminology", "Actions and energetics describe what an herb does. " * 10,
         "https://chriskresser.com/terms")
    site(services, "Chamomile", "Chamomile is calming, relaxing and slightly bitter. " * 10,
         "https://chriskresser.com/chamomile")
    passages, covered = services.library.search("What are chamomile's main actions and energetics?")
    assert covered
    assert passages[0].section == "Chamomile"


def test_old_spelling_in_a_book_is_found(services, tmp_path):
    book(services, tmp_path, "Old herbal", "Camomile is a gentle herb for the stomach and for sleep. " * 8)
    passages, covered = services.library.search("What is chamomile good for?")
    assert covered
    assert passages[0].title == "Old herbal"


def test_her_shelves_win_ties_with_site_articles(services, tmp_path):
    text = "Berberine supports insulin sensitivity and healthy blood sugar. " * 10
    site(services, "Berberine", text, "https://chriskresser.com/berberine")
    book(services, tmp_path, "Berberine notes", text, shelf="Supplements")
    passages, _ = services.library.search("berberine insulin")
    assert passages[0].shelf == "Supplements"


def test_protocol_section_is_covered_by_its_topic_in_a_new_library(services):
    site(services, "Mast cell basics", "Mast cell activation can flare with heat and stress. " * 10,
         "https://chriskresser.com/mast-cell")
    ask = "root causes, mechanisms and contributing factors of mast cell activation"
    assert not services.library.search(ask)[1]
    assert services.library.search(ask, about="mast cell activation")[1]
