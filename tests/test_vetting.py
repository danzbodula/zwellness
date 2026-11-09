"""The cross-vetted rating: every source checked alone, doses checked by code, and only independent sources counted."""

import json

import pytest

from momllm.core.library import Passage
from momllm.core.vetting import (
    CONTRADICTS,
    CORROBORATED,
    CROSS_VETTED,
    DISPUTED,
    DOSE_MISSING,
    NOT_CONFIRMED,
    NOT_VETTED,
    SINGLE_SOURCE,
    SUPPORTS,
    UNCLEAR,
    UNRELATED,
    Result,
    Vetter,
    amounts,
    independent_groups,
    rate,
    split_statements,
)


def result(key: str, verdict: str = SUPPORTS, level: str = "reliable", counts: bool = True, text: str = "") -> Result:
    return Result(f"Title {key}", f"https://{key}/a", "", "A kind", key, level, counts, verdict, text or f"own words from {key} " * 8)


@pytest.fixture
def rules(settings):
    return settings.vetting()


def test_three_independent_reliable_sources_are_cross_vetted(rules):
    assert rate([result("a"), result("b"), result("c")], rules) == (CROSS_VETTED, 3, 3)


def test_three_sources_need_two_reliable(rules):
    found = [result("a"), result("b", level="general"), result("c", level="general")]
    assert rate(found, rules) == (CORROBORATED, 3, 1)


def test_two_is_corroborated_and_one_is_a_single_source(rules):
    assert rate([result("a"), result("b")], rules)[0] == CORROBORATED
    assert rate([result("a")], rules)[0] == SINGLE_SOURCE


def test_no_support_is_not_confirmed(rules):
    assert rate([result("a", UNRELATED), result("b", DOSE_MISSING)], rules) == (NOT_CONFIRMED, 0, 0)


def test_a_reliable_source_disagreeing_is_disputed_even_with_support(rules):
    found = [result("a"), result("b"), result("c"), result("d", CONTRADICTS)]
    assert rate(found, rules)[0] == DISPUTED


def test_a_general_source_disagreeing_is_not_a_dispute(rules):
    found = [result("a"), result("b"), result("c"), result("d", CONTRADICTS, level="general")]
    assert rate(found, rules)[0] == CROSS_VETTED


def test_a_contested_site_never_counts(rules):
    assert rate([result("a"), result("b", counts=False), result("c", counts=False)], rules)[0] == SINGLE_SOURCE
    assert rate([result("a"), result("b", CONTRADICTS, counts=False)], rules)[0] == SINGLE_SOURCE


def test_an_unreadable_check_never_counts(rules):
    assert rate([result("a", UNCLEAR)], rules)[0] == NOT_CONFIRMED


def test_the_same_owner_counts_once(rules):
    assert rate([result("kresser"), result("kresser"), result("b")], rules)[1] == 2


def test_copied_text_counts_once(rules):
    words = "ashwagandha root is a warming adaptogen used for restless nervous states and poor sleep at night " * 3
    groups = independent_groups([result("a", text=words), result("b", text=f"Reprinted: {words}"), result("c")], 0.6)
    assert sorted(len(g) for g in groups) == [1, 2]


def test_amounts_read_ranges_and_spellings():
    assert amounts("80-900 mg") == {("80", "mg"), ("900", "mg")}
    assert amounts("3 grams") == amounts("3 g")
    assert amounts("500 mg") != amounts("1500 mg")
    assert amounts("1,000 IU") == {("1000", "iu")}


def test_statements_come_from_sentences_and_table_cells():
    found = split_statements(
        "Chamomile calms the digestive tract [1]. It is a gentle bitter herb [2].\n\n"
        "| Herb | Dose |\n|---|---|\n| **Rhodiola** | 300 mg twice daily [3] |\n| Holy basil | Not in your sources |\n\n"
        "**What to check**\n\n"
        "General knowledge: Bitter herbs are generally taken before meals."
    )
    assert [s.text for s in found[:2]] == ["Chamomile calms the digestive tract.", "It is a gentle bitter herb."]
    assert found[2].text == "Rhodiola, dose: 300 mg twice daily" and found[2].cited == [3]
    assert found[-1].general and "Bitter herbs" in found[-1].text
    assert not any("Not in your sources" in s.text or "What to check" in s.text for s in found)


class Scripted:
    """Answers each check by what its passage says, and records every call."""

    def __init__(self, verdicts: dict[str, str] | None = None) -> None:
        self.verdicts = verdicts or {}
        self.calls: list[str] = []

    def chat(self, messages, **_) -> str:
        content = messages[-1]["content"]
        self.calls.append(content)
        for word, verdict in self.verdicts.items():
            if word in content:
                return verdict
        return json.dumps({"quote": content.split("<passage>\n")[1].split("\n</passage>")[0], "verdict": SUPPORTS})


def passage(name: str, text: str = "Lemon balm helps sleep at night and calms the nerves.", url: str | None = None, shelf: str = "Websites") -> Passage:
    return Passage(title=name, page="", section="", text=text, similarity=0.5, shelf=shelf, url=f"https://{name}.example/a" if url is None else url)


def vetter(settings, services, models, passages) -> Vetter:
    v = Vetter(settings, models, services.library, services.web.sites if hasattr(services.web, "sites") else None)
    v.library = type("L", (), {"search": staticmethod(lambda _q: (passages, True))})
    return v


def test_each_source_is_checked_on_its_own(settings, services):
    models = Scripted()
    found = [passage("one"), passage("two", "Lemon balm helps sleep and eases nerves."), passage("three", "Valerian helps sleep and calms nerves.")]
    outcome = vetter(settings, services, models, found).vet({"answer": "Lemon balm helps sleep and calms nerves [1]."})
    assert len(models.calls) == 3
    assert sum("<passage>" in c for c in models.calls) == 3
    assert all(c.count("<passage>") == 1 for c in models.calls)
    assert len(outcome["statements"][0]["sources"]) == 3


def test_a_dose_only_counts_if_the_number_is_in_that_passage(settings, services):
    models = Scripted()
    found = [passage("one", "The usual amount is 300 mg twice a day."), passage("two", "The usual amount is 500 mg twice a day.")]
    row = vetter(settings, services, models, found).vet({"answer": "The usual amount is 300 mg twice a day [1]."})["statements"][0]
    assert [s["verdict"] for s in row["sources"]] == [SUPPORTS, DOSE_MISSING]
    assert len(models.calls) == 1  # the model never gets to confirm the dose the page doesn't hold
    assert row["rating"] == SINGLE_SOURCE and row["dose"] is True


def test_general_knowledge_is_not_vetted_and_costs_no_model_call(settings, services):
    models = Scripted()
    outcome = vetter(settings, services, models, [passage("one")]).vet({"answer": "General knowledge: Bitter herbs help the digestion overall."})
    assert outcome["statements"][0]["rating"] == NOT_VETTED and models.calls == []


def test_support_only_counts_if_the_quote_is_really_in_the_passage(settings, services):
    invented = json.dumps({"quote": "Lemon balm is the best sleep herb ever found.", "verdict": SUPPORTS})
    models = Scripted({"calms the nerves": invented})
    row = vetter(settings, services, models, [passage("one")]).vet({"answer": "Lemon balm helps sleep at night [1]."})["statements"][0]
    assert row["sources"][0]["verdict"] == UNRELATED and row["rating"] == NOT_CONFIRMED


def test_a_passage_with_none_of_the_words_costs_no_model_call(settings, services):
    models = Scripted()
    v = vetter(settings, services, models, [passage("one", "Granite quarries closed across the county last year.")])
    row = v.vet({"answer": "Lemon balm helps sleep at night [1]."})["statements"][0]
    assert models.calls == [] and row["sources"][0]["verdict"] == UNRELATED


def test_the_question_reaches_the_check(settings, services):
    models = Scripted()
    vetter(settings, services, models, [passage("one")]).vet({"answer": "Lemon balm helps sleep at night [1]."}, "About lemon balm?")
    assert "<question>\nAbout lemon balm?\n</question>" in models.calls[0]


def test_a_bad_model_reply_is_unclear(settings, services):
    models = Scripted({"calms the nerves": "not json"})
    row = vetter(settings, services, models, [passage("one")]).vet({"answer": "Lemon balm helps sleep at night [1]."})["statements"][0]
    assert row["sources"][0]["verdict"] == UNCLEAR and row["rating"] == NOT_CONFIRMED


def test_her_own_protocols_never_count_as_evidence(settings, services):
    models = Scripted()
    found = [passage("mine", url="", shelf="Protocols"), passage("two")]
    row = vetter(settings, services, models, found).vet({"answer": "Lemon balm helps sleep at night [1]."})["statements"][0]
    assert [s["title"] for s in row["sources"]] == ["two"]


def test_a_blocked_site_is_not_used_and_the_knob_changes_nothing(settings, services):
    sites = services.web.sites
    models = Scripted()
    found = [passage("one", url="https://www.mayoclinic.org/a"), passage("two", url="https://chriskresser.com/a")]
    sites.set_lean(10)  # at 10 the knob drops conventional sources from searches; the rating still sees them
    first = vetter(settings, services, models, found).vet({"answer": "Lemon balm helps sleep at night [1]."})["statements"][0]
    assert len(first["sources"]) == 2
    sites.block("conventional")
    second = vetter(settings, services, models, found).vet({"answer": "Lemon balm helps sleep at night [1]."})["statements"][0]
    assert [s["title"] for s in second["sources"]] == ["two"]


def test_sites_under_one_owner_share_a_key_but_papers_do_not(services):
    sites = services.web.sites
    assert sites.source_key("https://chriskresser.com/a") == sites.source_key("https://kresserinstitute.com/b")
    assert sites.source_key("https://pubmed.ncbi.nlm.nih.gov/1/") != sites.source_key("https://pubmed.ncbi.nlm.nih.gov/2/")


def test_the_providers_level_wins(services):
    sites = services.web.sites
    assert sites.level_of("www.webmd.com") == "general"
    sites.set_level("www.webmd.com", "reliable")
    assert sites.level_of("www.webmd.com") == "reliable"


def test_the_checks_are_capped_with_doses_first(settings, services):
    models = Scripted()
    v = vetter(settings, services, models, [passage("one", "The usual amount is 300 mg daily for most people.")])
    v.rules = v.rules.model_copy(update={"max_statements": 1})
    outcome = v.vet({"answer": "Lemon balm helps sleep at night [1]. The usual amount is 300 mg daily [1]."})
    assert [s["rating"] for s in outcome["statements"]] == [NOT_VETTED, SINGLE_SOURCE]
