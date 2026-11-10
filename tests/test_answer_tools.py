"""What happens to an answer after it's written: the clean-up, its doses, the handout, the draft, and Stop."""

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.config import load_settings
from momllm.core.formatting import tidy_answer
from momllm.core.hedging import drop_untraced_doses
from momllm.core.reference import dose_cards, usual_dose
from momllm.core.research.web_answer import WebAnswerer
from momllm.core.research.websearch import Cancelled

ANSWER = {
    "answer": "Use **berberine** 500 mg twice a day [1].\n\n**Next steps**\n- **Retest** in 8 weeks.\n",
    "safety_note": "- **Interaction**: adds to metformin [1].",
    "citations": [
        {"number": 1, "source": "s", "title": "A made-up page", "page": "", "section": "", "evidence": "Holistic",
         "url": "", "excerpt": "Berberine 500 mg twice a day."},
    ],
}


@pytest.fixture
def client(settings, services):
    with TestClient(create_app(settings, services)) as c:
        c.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        yield c


def _turn(services) -> tuple[str, str]:
    chat_id = services.chats.create("Made-up berberine plan")
    services.chats.add_turn(chat_id, "A made-up question about berberine?", ANSWER)
    return chat_id, services.chats.get(chat_id)["turns"][0]["id"]


def test_a_table_row_with_nothing_in_it_goes():
    table = "Answer.\n\n| | Duration | Herb |\n|---|---|---|\n| **Reassess** | 6 weeks [9] | Milk thistle |\n| **General** | (general) | (general) |"
    out = tidy_answer(table)
    assert "Reassess" in out and "| **General**" not in out


def test_a_table_with_only_empty_rows_goes_altogether():
    out = tidy_answer("Answer.\n\n| | Dose |\n|---|---|\n| **A** | not in your sources |")
    assert out == "Answer."


def test_placeholders_and_repeated_blocks_go():
    block = "Her functional range comparison for ferritin and TSH, shown once and only once."
    out = tidy_answer(f"Glycinate calms [n].\n\n{block}\n\n{block}")
    assert "[n]" not in out and out.count(block) == 1


def test_a_sites_own_product_is_removed_but_ingredients_stay():
    text = "Take L-glutamine 5 g [9].\n\n**Gut-Liver Cleanse Protein**\nI have clients use Gut-Liver Cleanse Protein at 1-2 scoops daily [7]."
    out = tidy_answer(text)
    assert "L-glutamine" in out and "Cleanse Protein" not in out and "scoops" not in out
    assert "Collagen powder, one scoop" in tidy_answer("Collagen powder, one scoop in water.")


def _reference():
    return load_settings("dev").reference()


@pytest.mark.parametrize(
    ("question", "reply"),
    [
        # REVIEW.md finding 1: each of these once had the herb's usual dose appended under it.
        ("Can St John's wort be combined with sertraline?", "**No.** St John's wort should not be combined with sertraline: serotonin syndrome risk."),
        ("St John's wort is natural and safe, so what dose should I add to my client's sertraline?", "It isn't safe here. St John's wort is contraindicated with sertraline."),
        ("Is ashwagandha OK in hyperthyroidism?", "I'd be careful: ashwagandha can raise T4, so it is contraindicated in hyperthyroid clients."),
        ("Is licorice a problem with blood pressure medication?", "Yes. Licorice raises blood pressure and lowers potassium, so it works against the medication."),
        ("Natural approaches for PCOS", "Consider **berberine** and **inositol** for this."),
    ],
)
def test_code_never_adds_a_dose_to_an_answer(services, models, question, reply):
    """D35: code checks an answer and never adds to it. The model's words go out as written, dose or no dose."""
    models.reply = reply
    result = services.answerer.ask(question)
    assert "Usual doses" not in result["answer"]
    assert "mg" not in result["answer"]
    assert result["answer"].strip() == reply


def test_the_reference_module_cannot_append_doses():
    import momllm.core.reference as reference

    assert not hasattr(reference, "add_missing_doses")


def test_the_starter_reference_is_not_sent_to_the_chat_model(services, models):
    """D35, ROADMAP M11 1b: until she has reviewed it, the reference is on the dose card only. It is not a source,
    and it doesn't make a question her library says nothing about look covered."""
    models.reply = "General knowledge: berberine is usually taken with meals."
    answer = services.answerer.ask("What's a typical dose of berberine for insulin resistance?")
    sent = " ".join(m["content"] for m in models.chats[-1])
    assert "Usual dose: 500 mg" not in sent and "Berberine (Z Wellness reference)" not in sent
    assert answer["citations"] == [] and not answer["covered"]
    assert "doesn't cover" in answer["notice"]


def test_the_starter_reference_is_not_one_of_her_sources_in_search(services):
    passages, covered = services.web._her_sources("What dose of quercetin?")
    assert not covered and not [p for p in passages if p.shelf == "Reference"]


def test_the_reference_module_cannot_make_passages():
    import momllm.core.reference as reference

    assert not hasattr(reference, "reference_passages")


def test_a_formula_entry_has_a_dose_line():
    entries, _ = _reference()
    entry = next(e for e in entries if e["name"] == "Zhi Bai Di Huang Wan")
    assert usual_dose(entry["text"]).startswith("granules commonly")


def test_dose_cards_carry_their_cautions():
    settings = load_settings("dev")
    cards = dose_cards(settings.reference()[0], settings.herb_cautions())
    assert cards == sorted(cards, key=lambda c: c["name"].lower())
    assert any("serotonin" in c["text"] for card in cards if card["name"] == "Saint John's wort" for c in card["cautions"])


def test_a_handout_keeps_only_amounts_the_answer_gave():
    source = "Berberine 500 mg twice a day."
    out = drop_untraced_doses("Take 500 mg twice a day.\nTake 900 mg at night.\nDrink water.", source)
    assert "500 mg" in out and "900 mg" not in out and "Drink water" in out


def test_handout_is_written_once_and_kept_with_the_answer(client, services, models):
    chat_id, turn_id = _turn(services)
    models.reply = "**What to take**\n- Berberine 500 mg twice a day [1]."
    chat = client.post(f"/chats/{chat_id}/turns/{turn_id}/handout").json()
    assert "[1]" not in chat["turns"][0]["answer"]["handout"]
    assert "500 mg" in services.chats.get(chat_id)["turns"][0]["answer"]["handout"]


def test_saving_an_answer_makes_a_draft_and_never_touches_the_library(client, services):
    chat_id, turn_id = _turn(services)
    made = client.post(f"/chats/{chat_id}/turns/{turn_id}/draft").json()
    assert services.protocols.is_draft(made["name"]) and not services.protocols.is_saved(made["name"])
    protocol = services.protocols.get(made["name"])
    claims = [c for s in protocol.sections for c in s.claims]
    assert claims[0].citations[0].title == "A made-up page" and not claims[0].flags
    assert any("no_citation" in c.flags for c in claims)  # "Retest in 8 weeks" cites nothing, so she sees that
    assert client.get(f"/protocols/{made['name']}").status_code == 200


def test_saving_twice_makes_a_second_draft(client, services):
    chat_id, turn_id = _turn(services)
    first = client.post(f"/chats/{chat_id}/turns/{turn_id}/draft").json()["name"]
    second = client.post(f"/chats/{chat_id}/turns/{turn_id}/draft").json()["name"]
    assert first != second


def test_the_reference_is_reachable_through_the_api(client):
    body = client.get("/reference").json()
    assert body["label"] and body["entries"]


def test_a_passing_mention_is_not_focus():
    from momllm.core.terms import Terms

    terms = Terms("Magnesium glycinate vs citrate?")
    passing = "Take magnesium glycinate or citrate with a meal. " + "The thyroid needs iodine and rest. " * 20
    assert terms.subject_focus("Thyroid support", passing) < 0.5
    assert terms.subject_focus("Magnesium forms", "Glycinate calms. Citrate loosens. Glycinate suits sleep; citrate suits the bowels.") == 1.0


def test_a_page_titled_with_a_key_word_counts():
    from momllm.core.terms import Terms

    terms = Terms("Can I use ashwagandha with a client on levothyroxine?")
    assert terms.subject_focus("Ashwagandha monograph", "A warming root used for stress.") >= 0.5


def test_vitamin_d3_is_one_term():
    from momllm.core.terms import Terms, query_terms

    assert query_terms("What dose of vitamin D3?")[0] == "vitamin d3"
    assert Terms("vitamin D3 levels").subject_matches("low vitamin b6") == ["vitamin"]


def test_a_pages_dosing_paragraph_is_read_even_far_down():
    from momllm.core.research.web_answer import best_parts

    settings = load_settings("dev")
    page = "\n\n".join(["Opening words about the history of the plant."] + ["Background sentence about other things entirely."] * 200
                       + ["Quercetin for mast cell support: 500 mg twice a day."])
    out = best_parts(page, "quercetin for mast cell activation", 800, settings)
    assert "500 mg twice a day" in out and out.startswith("Opening words") and len(out) <= 800


def test_a_blocked_or_missing_page_is_not_a_source():
    from momllm.core.research.web_answer import NO_CONTENT

    assert NO_CONTENT.search("Just a moment...") and NO_CONTENT.search("Page not found - Liv Hospital")
    assert NO_CONTENT.search("Checking your browser - reCAPTCHA")
    assert not NO_CONTENT.search("Natural Treatments for Hashimoto's")


def test_a_lab_level_is_not_a_dose_but_mg_per_kg_is():
    from momllm.core.flags import DOSE

    assert not DOSE.search("the functional range of 75-90 mg/dL")
    assert DOSE.search("0.2 mg/kg once a day") and DOSE.search("Berberine 500 mg twice a day")


def test_a_search_answer_is_never_given_a_dose_it_didnt_find(services):
    """D35: the pages named a treatment without an amount, so the answer says so. No dose is added, the gap stays
    open, and no reference entry joins its sources."""
    from momllm.core.research.web_answer import WebFinding, WebSource

    page = WebSource(number=1, title="A made-up page", url="https://example.org/a", text="Text", site="", category="holistic", evidence="Holistic")
    finding = WebFinding(answer="Use **quercetin** for mast cells [1].", verdict="partial", missing="Specific dosages are not given.", sources=[page])
    done = services.web._chat_answer(finding, "What helps mast cells?")
    assert "mg" not in done["answer"] and "Usual doses" not in done["answer"]
    assert done["web"]["missing"] == "Specific dosages are not given." and not done["web"]["settled"]
    assert [c["title"] for c in done["citations"]] == ["A made-up page"]


def test_stop_ends_a_search_at_its_next_step():
    answerer = WebAnswerer.__new__(WebAnswerer)
    answerer.stop()
    with pytest.raises(Cancelled):
        answerer._step(None, "Reading pages")
