"""REVIEW.md findings 8 and 9: Search keeps its best answer, stops searching and reading at a hard time limit, and
never lets words from her own passages shape a search. Made-up pages only."""

from momllm.core.errors import AppError
from momllm.core.library import Passage
from momllm.core.research.web_answer import WebAnswerer
from momllm.core.sites import SiteDirectory
from test_web_answer import FakeEngine, answerer, finding, hit

FIRST, SECOND = "https://chriskresser.com/made-up", "https://chriskresser.com/made-up-2"
QUESTION = "What helps mast cell activation?"


def two_round_engine() -> FakeEngine:
    engine = FakeEngine({FIRST: "A made-up page about mast cell activation. " * 30, SECOND: "A second made-up page. " * 30})
    engine.results = {
        "mast cell activation help": [hit(FIRST, "A mast cell activation page")],
        "mast cell activation herbs": [hit(SECOND, "A second mast cell activation page")],
    }
    return engine


def two_rounds(models):
    models.web_queries = [["mast cell activation help"], ["mast cell activation herbs"]]


# ---- Finding 8: the best answer is kept ----


def test_an_empty_second_round_does_not_replace_a_usable_first_answer(settings, models):
    two_rounds(models)
    models.web_findings = [finding("partial", "Quercetin is described [1].", missing="No amounts."), finding("none", "")]
    result = answerer(settings, models, two_round_engine()).answer(QUESTION)
    assert "Quercetin is described" in result.answer and result.verdict == "partial"
    assert result.rounds == 2 and len(result.sources) == 2  # it did look again; it kept what was better


def test_a_model_error_in_the_second_round_keeps_the_first_answer(settings, models):
    two_rounds(models)
    models.web_findings = [finding("partial", "Quercetin is described [1].", missing="No amounts.")]
    real, writes = models.chat, []

    def chat(messages, **kwargs):
        if "verdict" in ((kwargs.get("schema") or {}).get("properties") or {}):
            writes.append(1)
            if len(writes) == 2:
                raise AppError("The model stopped.")
        return real(messages, **kwargs)

    models.chat = chat
    result = answerer(settings, models, two_round_engine()).answer(QUESTION)
    assert "Quercetin is described" in result.answer
    assert "couldn't be written" in result.missing


def test_a_better_second_round_still_wins(settings, models):
    two_rounds(models)
    models.web_findings = [finding("partial", "Quercetin is described [1].", missing="No amounts."), finding("definitive", "Quercetin and nettle [1][2].")]
    result = answerer(settings, models, two_round_engine()).answer(QUESTION)
    assert "nettle" in result.answer and result.verdict == "definitive"


# ---- Finding 8: a hard time limit on searching and reading ----


def test_past_the_time_limit_no_further_search_or_page_is_started(settings, models):
    settings.websearch.chat_limit_seconds = 0
    engine = FakeEngine({FIRST: "A made-up page about mast cell activation. " * 30})
    engine.results = {"mast cell activation help": [hit(FIRST, "A mast cell activation page"), hit(SECOND, "A second mast cell activation page")]}
    models.web_queries = [["mast cell activation help", "mast cell activation diet", "mast cell activation herbs"]]
    result = answerer(settings, models, engine).answer(QUESTION)
    assert engine.searches == ["mast cell activation help"]  # one search, so there is something to answer from
    assert engine.fetches == [FIRST]
    assert result.rounds == 1


def test_each_engine_call_is_given_no_longer_than_what_remains(settings, models):
    settings.websearch.chat_limit_seconds = 20
    engine = FakeEngine({FIRST: "A made-up page about mast cell activation. " * 30})
    engine.results = {"mast cell activation help": [hit(FIRST, "A mast cell activation page")]}
    models.web_queries = [["mast cell activation help"]]
    answerer(settings, models, engine).answer(QUESTION)
    assert engine.seconds and all(0 < s <= 20 for s in engine.seconds)


# ---- Finding 9 (D30): her passages never shape a search ----


def test_words_from_her_own_passages_never_reach_the_search_planner(settings, models):
    def her_sources(question):
        return [Passage(title="A made-up book", page="12", section="Mast cells", text="Canaryroot calms mast cells. " * 10, similarity=1.0)], True

    two_rounds(models)
    models.web_findings = [
        finding("partial", "Her book names an herb [1].", missing="The canaryroot dose is not in the passages."),
        finding("partial", "Still only the herb [1].", missing="The canaryroot dose is still missing."),
        finding("definitive", "A made-up answer [2]."),
    ]
    WebAnswerer(settings, two_round_engine(), SiteDirectory(settings), models, local_search=her_sources).answer(QUESTION)
    planning = [m for call in models.chats for m in call if "Already searched" in m["content"]]
    assert planning, "a second round was planned"
    assert not any("canaryroot" in m["content"].lower() for m in planning)


def test_without_her_passages_the_planner_is_told_what_is_missing(settings, models):
    two_rounds(models)
    models.web_findings = [finding("partial", "Quercetin is described [1].", missing="No amounts for quercetin."), finding("definitive", "Done [2].")]
    answerer(settings, models, two_round_engine()).answer(QUESTION)
    planning = [m for call in models.chats for m in call if "Already searched" in m["content"]]
    assert any("No amounts for quercetin" in m["content"] for m in planning)
