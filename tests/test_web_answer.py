"""Search mode in a chat: bounded rounds, a direct dose, and a plain 'no definitive answer' when none exists.

The engine is faked at search/fetch, so no page is ever requested. The model is the shared FakeModels.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.core.keys import ensure_secret
from momllm.core.research.web_answer import WebAnswerer
from momllm.core.research.websearch import FetchedPage, SearchResult
from momllm.core.services import build_services
from momllm.core.site_index import SiteIndex
from momllm.core.sites import SiteDirectory


class FakeEngine:
    """Stands in for qwen-websearch. It records what would have gone out."""

    def __init__(self, pages: dict[str, str] | None = None) -> None:
        self.pages = pages or {}
        self.results: dict[str, list[dict]] = {}
        self.default = [{"title": "A made-up page", "url": "https://chriskresser.com/made-up", "snippet": "A made-up snippet."}]
        self.searches: list[str] = []
        self.fetches: list[str] = []
        self.seconds: list[float] = []  # the time each call was allowed
        self.progress = ""

    def check(self) -> Path:
        return Path("fake-engine")

    def search(self, query: str, top: int = 8, seconds: float | None = None) -> list[SearchResult]:
        self.searches.append(query)
        self.seconds.append(seconds)
        if query in self.results:
            rows = self.results[query]
        elif not self.default:
            rows = []
        else:
            rows = [{
                "title": f"A made-up page about {query}",
                "url": self.default[0]["url"],
                "snippet": f"A made-up snippet about {query}.",
            }]
        return [SearchResult(**r) for r in rows]

    def fetch(self, url: str, max_chars: int | None = None, seconds: float | None = None) -> FetchedPage:
        self.fetches.append(url)
        self.seconds.append(seconds)
        text = self.pages.get(url)
        if text is None:
            raise AssertionError(f"the test didn't plan for {url}")
        return FetchedPage(url=url, title="A made-up page", via="http", status=200, chars=len(text), text=text)

    def available(self) -> bool:
        return True


def hit(url: str, title: str = "A made-up page", snippet: str = "A made-up snippet.") -> dict:
    return {"title": title, "url": url, "snippet": snippet}


def finding(verdict: str, answer: str, missing: str = "", safety: str = "", title: str = "A made-up chat") -> dict:
    return {"verdict": verdict, "answer": answer, "safety_note": safety, "missing": missing, "title": title}


@pytest.fixture
def engine() -> FakeEngine:
    return FakeEngine({"https://chriskresser.com/made-up": "Ivermectin 0.2 mg/kg once a day for 10-14 days. " * 20})


def answerer(settings, models, engine: FakeEngine) -> WebAnswerer:
    return WebAnswerer(settings, engine, SiteDirectory(settings), models)


def test_a_definitive_answer_stops_after_one_round(settings, models, engine):
    models.web_queries = [["ivermectin covid dosage protocol"]]
    models.web_findings = [finding("definitive", "**0.2 mg/kg** once a day for 10-14 days [1].")]
    result = answerer(settings, models, engine).answer("What is the recommended dosage of ivermectin for COVID?")
    assert engine.searches == ["ivermectin covid dosage protocol"]
    assert len(engine.fetches) == 1
    assert result.verdict == "definitive"
    assert result.rounds == 1
    assert "0.2 mg/kg" in result.answer
    assert result.sources[0].url == "https://chriskresser.com/made-up"
    assert result.sources[0].category == "holistic"  # from the site directory, never the page
    assert result.queries == ["ivermectin covid dosage protocol"]


def test_a_partial_answer_searches_a_second_round_and_then_settles(settings, models, engine):
    engine.results = {
        "ivermectin protocol": [hit("https://chriskresser.com/made-up", "A made-up ivermectin page")],
        "ivermectin mg/kg dosing": [hit("https://pubmed.ncbi.nlm.nih.gov/second", "A second ivermectin page")],
    }
    engine.pages["https://pubmed.ncbi.nlm.nih.gov/second"] = "The dose is 0.2 mg/kg. " * 20
    models.web_queries = [["ivermectin protocol"], ["ivermectin mg/kg dosing"]]
    models.web_findings = [
        finding("partial", "The protocol is described [1].", missing="No dose in the page."),
        finding("definitive", "**0.2 mg/kg** once a day [2]."),
    ]
    result = answerer(settings, models, engine).answer("What is the dose of ivermectin for COVID?")
    assert engine.searches == ["ivermectin protocol", "ivermectin mg/kg dosing"]
    assert result.rounds == 2
    assert result.verdict == "definitive"
    assert [s.number for s in result.sources] == [1, 2]
    assert result.queries == ["ivermectin protocol", "ivermectin mg/kg dosing"]


def test_when_time_is_up_the_answer_so_far_stands_and_nothing_is_searched_again(settings, models, engine):
    settings.websearch.chat_seconds = 0
    models.web_queries = [["ivermectin protocol"]]
    models.web_findings = [finding("partial", "The protocol is described [1].", missing="No dose in the page.")]
    result = answerer(settings, models, engine).answer("What is the dose of ivermectin for COVID?")
    assert engine.searches == ["ivermectin protocol"]
    assert result.rounds == 1 and "protocol is described" in result.answer


def test_a_partial_answer_that_gives_the_dose_is_settled(settings, models, engine):
    models.web_queries = [["ivermectin covid dosage"]]
    models.web_findings = [
        finding("partial", "**0.2 mg/kg once a day for 10-14 days** [1].", missing="The formulation isn't stated.")
    ]
    result = answerer(settings, models, engine).answer("What is the recommended dosage of ivermectin for COVID?")
    assert engine.searches == ["ivermectin covid dosage"]  # no second round for a secondary detail
    assert result.settled is True
    assert result.verdict == "partial" and result.rounds == 1


def test_a_partial_protocol_with_doses_is_settled_with_a_note(settings, models, engine):
    models.web_queries = [["chronic constipation natural remedies"]]
    models.web_findings = [
        finding(
            "partial",
            "A **3-phase protocol** using **psyllium 3.5 g** and **magnesium citrate 300 mg** helps [1].",
            missing="The slippery elm dose isn't given.",
        )
    ]
    result = answerer(settings, models, engine).answer("How to cure chronic constipation naturally")
    assert result.settled is True
    assert result.verdict == "partial"
    assert result.missing == "The slippery elm dose isn't given."
    assert engine.searches == ["chronic constipation natural remedies"]  # no second round


def test_a_definitive_verdict_without_a_dose_is_not_settled(settings, models, engine):
    engine.results = {
        "ivermectin protocol": [hit("https://chriskresser.com/made-up", "A made-up ivermectin page")],
        "ivermectin dosing mg/kg": [hit("https://pubmed.ncbi.nlm.nih.gov/second", "A second ivermectin page")],
    }
    engine.pages["https://pubmed.ncbi.nlm.nih.gov/second"] = "The protocol is described without a dose. " * 20
    models.web_queries = [["ivermectin protocol"], ["ivermectin dosing mg/kg"]]
    models.web_findings = [
        finding("definitive", "Follow the protocol [1]."),  # no number, so the dose question is still open
        finding("partial", "The pages describe the protocol but give no dose [2].", missing="No dose was found."),
    ]
    result = answerer(settings, models, engine).answer("What is the recommended dosage of ivermectin for COVID?")
    assert result.verdict == "partial"
    assert result.rounds == 2
    assert result.missing == "No dose was found."


def test_no_results_says_so_instead_of_guessing(settings, models, engine):
    engine.default = []
    models.web_queries = [["a made-up question"]]
    result = answerer(settings, models, engine).answer("a made-up question")
    assert result.verdict == "none"
    assert result.sources == []
    assert "couldn't find anything" in result.answer


def test_the_safety_note_is_kept_as_the_model_wrote_it(settings, models, engine):
    models.web_queries = [["ivermectin protocol"]]
    models.web_findings = [
        finding(
            "definitive",
            "**0.2 mg/kg** once a day [1].",
            safety="- **Dose limit**: Ivermectin requires a physician's prescription [1].\n"
            "- **Interaction**: it can add to warfarin's effect [1].",
        )
    ]
    result = answerer(settings, models, engine).answer("What is the recommended dosage of ivermectin for COVID?")
    assert "requires a physician's prescription" in result.safety_note  # D35: code removes no caution
    assert "warfarin" in result.safety_note


def test_holistic_sites_are_read_before_the_rest(settings, models, engine):
    engine.results = {
        "a question": [
            hit("https://www.mayoclinic.org/made-up", "A conventional magnesium page"),
            hit("https://www.mercola.com/made-up", "A contested magnesium page"),
            hit("https://chriskresser.com/holistic", "A holistic magnesium page"),
        ]
    }
    for url in ("https://www.mayoclinic.org/made-up", "https://www.mercola.com/made-up"):
        engine.pages[url] = "A made-up page about the question. " * 20
    engine.pages["https://chriskresser.com/holistic"] = "A made-up holistic page. " * 20
    models.web_queries = [["a question"]]
    models.web_findings = [finding("definitive", "A direct answer [1].")]
    result = answerer(settings, models, engine).answer("a made-up question about magnesium")
    assert engine.fetches == [
        "https://chriskresser.com/holistic",
        "https://www.mayoclinic.org/made-up",
        "https://www.mercola.com/made-up",
    ]
    assert result.sources[0].category == "holistic"


def test_a_blocked_site_is_never_read(settings, models):
    engine = FakeEngine({"https://www.mayoclinic.org/made-up": "A made-up page. " * 20})
    engine.results = {
        "a question": [
            hit("https://www.chriskresser.com/blocked", "A blocked magnesium page"),
            hit("https://www.mayoclinic.org/made-up", "A conventional magnesium page"),
        ]
    }
    sites = SiteDirectory(settings)
    sites.block("chriskresser.com")
    models.web_queries = [["a question"]]
    models.web_findings = [finding("definitive", "A direct answer [1].")]
    result = WebAnswerer(settings, engine, sites, models).answer("a made-up magnesium question")
    assert engine.fetches == ["https://www.mayoclinic.org/made-up"]
    assert result.sources[0].category == "conventional"


def test_an_unlisted_site_is_read_after_listed_ones(settings, models):
    """The developer's decision, 8 November 2026: most good holistic results are practitioners not in her list."""
    engine = FakeEngine({
        "https://unlisted.example/made-up": "Magnesium glycinate 200-400 mg in the evening. " * 20,
        "https://chriskresser.com/made-up": "Magnesium glycinate 300 mg at night. " * 20,
    })  # fmt: skip
    engine.results = {"a question": [hit("https://unlisted.example/made-up", "An unlisted magnesium page"),
                                     hit("https://chriskresser.com/made-up", "A listed magnesium page")]}  # fmt: skip
    models.web_queries = [["a question"]]
    models.web_findings = [finding("definitive", "**300 mg** at night [1].")]
    WebAnswerer(settings, engine, SiteDirectory(settings), models).answer("a made-up magnesium question")
    assert engine.fetches == ["https://chriskresser.com/made-up", "https://unlisted.example/made-up"]


def test_unlisted_sites_stay_out_when_she_blocks_them(settings, models):
    sites = SiteDirectory(settings)
    sites.block("unknown") if "unknown" in sites._names() else sites.save(sites.prefs().model_copy(update={"blocked": ["unknown"]}))
    engine = FakeEngine()
    engine.results = {"a question": [hit("https://unlisted.example/made-up", "An unlisted magnesium page")]}
    models.web_queries = [["a question"]]
    result = WebAnswerer(settings, engine, sites, models).answer("a made-up magnesium question")
    assert engine.fetches == []
    assert result.verdict == "none"


def test_her_books_are_read_before_any_web_query(settings, models, engine):
    from momllm.core.library import Passage

    page = Passage(
        title="A made-up herbal",
        page="42",
        section="Ivermectin",
        text="Ivermectin 0.2 mg/kg once a day for 10 to 14 days is the protocol discussed for COVID-19. " * 10,
        similarity=1.0,
        evidence="Her reference book",
    )
    models.web_findings = [finding("definitive", "**0.2 mg/kg** once a day for 10-14 days [1].")]
    result = WebAnswerer(
        settings, engine, SiteDirectory(settings), models, local_search=lambda _: ([page], True)
    ).answer("What is the dosage of ivermectin for COVID?")
    assert engine.searches == []
    assert result.rounds == 0 and result.queries == []
    assert result.sources[0].page == "42" and result.sources[0].evidence == "Her reference book"


def test_her_downloaded_holistic_articles_answer_before_any_query(settings, models, engine):
    sites = SiteDirectory(settings)
    index = SiteIndex(settings, sites)
    index.upsert(
        "chriskresser.com",
        "https://chriskresser.com/ivermectin-dosing",
        "Ivermectin dosing",
        "",
        "",
        "Ivermectin 0.2 mg/kg once a day for 10 to 14 days is the protocol discussed for COVID-19. " * 10,
    )
    models.web_findings = [finding("definitive", "**0.2 mg/kg** once a day for 10-14 days [1].")]
    result = WebAnswerer(settings, engine, sites, models, index).answer("What is the dosage of ivermectin for COVID?")
    assert engine.searches == []  # nothing left the PC
    assert result.rounds == 0 and result.queries == []
    assert result.sources[0].url == "https://chriskresser.com/ivermectin-dosing"
    assert "0.2 mg/kg" in result.answer


def test_an_off_topic_caution_is_dropped_from_a_web_answer(settings, models, engine):
    from momllm.core.research.web_answer import WebFinding, WebSource

    services = build_services(settings, models, web_engine=engine)
    page = WebSource(
        number=1, title="A made-up page", url="https://chriskresser.com/x", text="Ivermectin 0.2 mg/kg.",
        site="Chris Kresser", category="holistic", evidence="Holistic practitioner source",
    )  # fmt: skip
    finding = WebFinding(
        answer="**0.2 mg/kg** once a day [1].",
        safety_note="- **Interaction**: Alpha lipoic acid can cause hypoglycemia [1].\n"
        "- **Interaction**: Ivermectin adds to warfarin's effect [1].",
        sources=[page],
        settled=True,
    )
    answer = services.web._chat_answer(finding, "what is the recommended dosage of ivermectin for covid")
    assert "alpha lipoic" not in answer["safety_note"]
    assert "warfarin" in answer["safety_note"]


def test_mojibake_from_a_page_is_cleaned():
    from momllm.core.research.web_answer import _clean_text

    assert _clean_text("300â400 mg and the patientâs dose") == "300–400 mg and the patient’s dose"


def test_a_malformed_table_separator_is_rebuilt():
    from momllm.core.research.web_answer import _tidy_tables

    text = "| Step | What | Dose |\n| :--- | :--- :--- | :--- |\n| 1 | Fiber | 3.5g |"
    assert "| --- | --- | --- |" in _tidy_tables(text)


def test_a_page_that_only_matches_one_common_word_is_not_read(settings, models, engine):
    engine.results = {
        "chronic constipation natural remedies": [
            hit("https://dictionary.example/chronic", "CHRONIC Definition & Meaning", "Continuing for a long time."),
            hit(
                "https://chriskresser.com/constipation",
                "13 home remedies to relieve constipation naturally",
                "Water, fiber and movement can help.",
            ),
        ]
    }
    engine.pages["https://chriskresser.com/constipation"] = "Constipation remedies: water, fiber, movement. " * 20
    models.web_queries = [["chronic constipation natural remedies"]]
    models.web_findings = [finding("definitive", "Use water and fiber [1].")]
    result = answerer(settings, models, engine).answer("How to cure chronic constipation naturally")
    assert engine.fetches == ["https://chriskresser.com/constipation"]
    assert result.sources[0].url == "https://chriskresser.com/constipation"


def test_a_web_chat_stores_its_mode_sources_and_title(settings, models, engine):
    services = build_services(settings, models, web_engine=engine)
    models.web_queries = [["ivermectin covid dosage"]]
    models.web_findings = [finding("definitive", "**0.2 mg/kg** once a day [1].", title="Ivermectin dosing")]
    client = TestClient(create_app(settings, services))
    headers = {"Authorization": f"Bearer {ensure_secret(settings.api_token_path)}"}

    started = client.post("/chats", json={"question": "What is the dosage of ivermectin for COVID?", "mode": "web"}, headers=headers).json()
    services.jobs.wait_until_idle()
    chat = client.get(f"/chats/{started['id']}", headers=headers).json()
    answer = chat["turns"][0]["answer"]
    assert chat["title"] == "Ivermectin dosing"
    assert answer["mode"] == "web"
    assert answer["covered"] is True and answer["notice"] == ""
    assert answer["citations"][0]["url"] == "https://chriskresser.com/made-up"
    assert answer["web"]["verdict"] == "definitive"
    assert answer["web"]["expandable"] is True
    assert answer["web_sources"][0]["url"] == "https://chriskresser.com/made-up"
    assert "writer" in models.roles  # the writer model, not the chat model

    turn = chat["turns"][0]
    models.reply = "The whole protocol [1]."
    expanded = client.post(f"/chats/{chat['id']}/turns/{turn['id']}/expand", headers=headers).json()
    assert expanded["turns"][0]["answer"]["web_expanded"] == "The whole protocol [1]."
    assert "<short_answer>" in models.chats[-1][-1]["content"]
    assert "<sources>" in models.chats[-1][-1]["content"]
    stored = client.get(f"/chats/{chat['id']}", headers=headers).json()
    assert stored["turns"][0]["answer"]["mode"] == "web"


def test_a_web_follow_up_never_sees_the_earlier_turn(settings, models, engine):
    services = build_services(settings, models, web_engine=engine)
    client = TestClient(create_app(settings, services))
    headers = {"Authorization": f"Bearer {ensure_secret(settings.api_token_path)}"}
    first = client.post("/chats", json={"question": "A first question about magnesium"}, headers=headers).json()
    services.jobs.wait_until_idle()
    models.chats.clear()
    client.post(f"/chats/{first['id']}/ask", json={"question": "A second question about zinc", "mode": "web"}, headers=headers)
    services.jobs.wait_until_idle()
    sent = "\n".join(str(m.get("content", "")) for call in models.chats for m in call)
    assert "A first question about magnesium" not in sent
    assert "A second question about zinc" in sent


def test_bad_json_is_a_partial_answer_not_a_crash(settings, models, engine):
    from momllm.core.research.web_answer import _finding

    result = _finding('{"verdict": "definitive", "answer": ')
    assert result.verdict == "none"
    assert result.missing == "The answer wasn't readable."


def test_a_detail_field_sits_under_the_headline(settings, models, engine):
    from momllm.core.research.web_answer import _finding

    raw = json.dumps({
        "verdict": "definitive",
        "answer": "**0.2 mg/kg** once a day [1].",
        "detail": "**How it's used**: taken by mouth for 10 to 14 days [1].",
        "safety_note": "", "missing": "", "title": "A made-up chat",
    })  # fmt: skip
    result = _finding(raw)
    assert result.answer.startswith("**0.2 mg/kg** once a day [1].")
    assert "**How it's used**" in result.answer


def test_a_fenced_json_finding_is_read(settings, models, engine):
    from momllm.core.research.web_answer import _finding

    raw = "```json\n" + json.dumps(finding("definitive", "**0.2 mg/kg** [1].")) + "\n```"
    result = _finding(raw)
    assert result.verdict == "definitive" and result.title == "A made-up chat"


def test_a_query_with_a_personal_detail_is_never_sent(settings, models, engine):
    """A chat can mention a client, and the planner can copy a name, an age or a lab value into a query."""
    models.web_queries = [[
        "Mrs Jones ferritin iron dose", "iron dose for a 54 year old", "ferritin 12 ng/mL iron dose", "iron dosage low ferritin",
    ]]  # fmt: skip
    models.web_findings = [finding("definitive", "**18 mg** a day [1].")]
    answerer(settings, models, engine).answer("Mrs Jones, 54, ferritin 12 ng/mL: what iron dose?")
    assert engine.searches == ["iron dosage low ferritin"]


def test_nothing_is_searched_when_every_query_is_personal(settings, models, engine):
    models.web_queries = [["Mrs Jones iron dose"]]
    result = answerer(settings, models, engine).answer("Mrs Jones, 54: what iron dose?")
    assert engine.searches == []
    assert result.verdict == "none" and "Nothing was searched" in result.answer


def test_a_failed_plan_never_sends_a_personal_question(settings, models, engine):
    models.web_queries = [[]]  # the planner returned nothing usable
    answerer(settings, models, engine).answer("What iron dose for my client, ferritin 12 ng/mL?")
    assert engine.searches == []
