"""What happens to an answer after it's written: the clean-up, its doses, the handout, the draft, and Stop."""

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.config import load_settings
from momllm.core.formatting import tidy_answer
from momllm.core.hedging import drop_gatekeeping, drop_untraced_doses
from momllm.core.reference import add_missing_doses, dose_cards, reference_passages, usual_dose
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


def test_a_referral_to_their_physician_is_dropped():
    assert drop_gatekeeping("- **Interaction**: adds to warfarin. Talk to their physician.") == "- **Interaction**: adds to warfarin."


def _reference():
    return load_settings("dev").reference()


def test_a_named_herb_without_a_dose_gets_it_cited():
    entries, label = _reference()
    passages = reference_passages("Natural approaches for PCOS", entries, label)
    out = add_missing_doses("Consider **berberine** and **inositol** for this.", passages, entries)
    assert "**Usual doses**" in out and "500 mg two to three times a day" in out and "[1]" in out


def test_no_dose_is_added_beside_a_dose_or_an_avoid():
    entries, label = _reference()
    passages = reference_passages("What dose of berberine?", entries, label)
    given = "Berberine 500 mg twice a day [1]."
    assert add_missing_doses(given, passages, entries) == given
    avoided = "Avoid berberine in pregnancy [1]."
    assert add_missing_doses(avoided, passages, entries) == avoided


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


def test_stop_ends_a_search_at_its_next_step():
    answerer = WebAnswerer.__new__(WebAnswerer)
    answerer.stop()
    with pytest.raises(Cancelled):
        answerer._step(None, "Reading pages")
