"""REVIEW.md finding 7: what Search may send. A number or a measured value never leaves; a word that could be a name
waits for her tap; and Stop sends nothing more. Made-up names and questions only."""

import pytest

from momllm.config import WebSearchSettings
from momllm.core.research.web_answer import outbound, unfamiliar
from momllm.core.research.websearch import Cancelled, RunResult, WebSearch
from test_web_answer import FakeEngine, answerer, finding

PAGE = "https://chriskresser.com/made-up"


@pytest.fixture
def engine() -> FakeEngine:
    return FakeEngine({PAGE: "A made-up page about mast cells. " * 30})


# ---- Dropped outright: a number that could be a record number, an age or a lab value ----


@pytest.mark.parametrize("query", ["MRN 4471823 thyroid", "TSH 6.2 fatigue herbs", "ferritin 18 hair loss", "born 1961 thyroid"])
def test_a_bare_number_never_leaves(query):
    assert outbound([query]) == []


@pytest.mark.parametrize(
    "query",
    ["type 2 diabetes berberine", "stage 3 kidney disease herbs", "vitamin B12 dosing", "omega-3 dose", "5-HTP sleep", "CoQ10 statins"],
)
def test_a_number_that_is_part_of_a_name_is_fine(query):
    assert outbound([query]) == [query]


# ---- Held for her tap: a capitalised word that isn't in her vocabulary ----


def known(word: str) -> bool:
    return word in {"hashimoto", "mcas", "flare", "protocol", "what", "berberine", "lyme"}


def test_a_word_that_could_be_a_name_is_found():
    assert unfamiliar("Maria Lopez MCAS flare protocol", "", known) == ["Maria", "Lopez"]
    assert unfamiliar("J. Lopez Hashimoto's", "", known) == ["Lopez"]
    assert unfamiliar("Hashimoto's flare protocol", "", known) == []
    assert unfamiliar("Berberine for Lyme", "", known) == []


def test_a_name_she_typed_is_found_when_the_planner_lowercases_it():
    assert unfamiliar("maria lopez mcas flare protocol", "What helps Maria Lopez with her MCAS flare?", known) == ["maria", "lopez"]
    assert unfamiliar("mcas flare protocol", "What helps Maria Lopez with her MCAS flare?", known) == []


def test_searches_with_an_unfamiliar_word_wait_for_her_tap(settings, models, engine):
    models.web_queries = [["Zorblatt mast cell protocol", "mast cell flare protocol"]]
    result = answerer(settings, models, engine).answer("What is the Zorblatt protocol for mast cells?")
    assert engine.searches == [] and engine.fetches == []  # nothing has left
    assert result.confirm == ["Zorblatt mast cell protocol", "mast cell flare protocol"]
    assert result.verdict == "none" and result.queries == []


def test_her_tap_sends_exactly_the_searches_she_saw(settings, models, engine):
    shown = ["Zorblatt mast cell protocol", "mast cell flare protocol"]
    models.web_findings = [finding("definitive", "A made-up answer [1].")]
    result = answerer(settings, models, engine).answer("What is the Zorblatt protocol for mast cells?", approved=shown)
    assert engine.searches == shown
    assert result.queries == shown and result.confirm == []
    assert len(models.chats) == 1  # the one call that writes the answer: no new search was planned in their place


def test_a_tapped_search_still_passes_the_hard_check(settings, models, engine):
    result = answerer(settings, models, engine).answer(
        "What is the Zorblatt protocol?", approved=["Zorblatt protocol ferritin 18", "Mrs Testperson Zorblatt"]
    )
    assert engine.searches == []
    assert "Nothing was searched" in result.answer


def test_a_second_round_never_sends_a_new_unfamiliar_word(settings, models, engine):
    models.web_queries = [["mast cell protocol"], ["Quuxley mast cell dosing", "mast cell stabiliser dosing"]]
    models.web_findings = [finding("partial", "A made-up start [1].", missing="No amounts."), finding("definitive", "A made-up end [1].")]
    engine.results = {"mast cell stabiliser dosing": [{"title": "mast cell activation page two", "url": PAGE + "-2", "snippet": "mast cell"}]}
    engine.pages[PAGE + "-2"] = "A second made-up page about mast cells. " * 30
    answerer(settings, models, engine).answer("What helps mast cell activation?")
    assert engine.searches == ["mast cell protocol", "mast cell stabiliser dosing"]


def test_a_failed_plan_holds_the_raw_question_for_her_tap(settings, models, engine):
    models.web_queries = [[]]
    result = answerer(settings, models, engine).answer("What helps Zorblatt syndrome?")
    assert engine.searches == []
    assert result.confirm == ["What helps Zorblatt syndrome?"]


# ---- Stop ----


class StoppingEngine(FakeEngine):
    def search(self, query, top=8, seconds=None):
        self.searches.append(query)
        raise Cancelled("Stopped.")


def test_stop_sends_no_further_search(settings, models):
    engine = StoppingEngine()
    models.web_queries = [["mast cell protocol", "mast cell diet", "mast cell herbs"]]
    with pytest.raises(Cancelled):
        answerer(settings, models, engine).answer("What helps mast cell activation?")
    assert engine.searches == ["mast cell protocol"]


class StopOnRead(FakeEngine):
    def fetch(self, url, max_chars=None, seconds=None):
        self.fetches.append(url)
        raise Cancelled("Stopped.")


def test_stop_while_reading_a_page_ends_the_answer(settings, models):
    engine = StopOnRead()
    engine.results = {"mast cell protocol": [
        {"title": "mast cell activation page", "url": PAGE, "snippet": "mast cell"},
        {"title": "mast cell activation page", "url": PAGE + "-2", "snippet": "mast cell"},
    ]}
    models.web_queries = [["mast cell protocol"]]
    with pytest.raises(Cancelled):
        answerer(settings, models, engine).answer("What helps mast cell activation?")
    assert engine.fetches == [PAGE]


class CancelledRunner:
    def __init__(self):
        self.calls = 0

    def run(self, args, *, cwd, env, timeout, progress):
        self.calls += 1
        return RunResult(exit_code=1, stdout="", stderr="", cancelled=True)

    def cancel(self):
        return True


def test_stop_does_not_try_the_next_search_provider(settings, tmp_path):
    script = tmp_path / "engine.ps1"
    script.write_text("# a made-up engine", encoding="utf-8")
    cfg = settings.websearch.model_copy(update={"script": script, "backend": "brave", "fallbacks": ["tavily"]})
    assert isinstance(cfg, WebSearchSettings)
    runner = CancelledRunner()
    with pytest.raises(Cancelled):
        WebSearch(cfg, runner=runner).search("mast cell protocol")
    assert runner.calls == 1


# ---- Through the app: held, shown, then sent on her tap ----


def test_the_app_holds_the_searches_and_sends_them_on_her_tap(settings, models, engine):
    from fastapi.testclient import TestClient

    from momllm.api.app import create_app
    from momllm.core.keys import ensure_secret
    from momllm.core.services import build_services

    services = build_services(settings, models, web_engine=engine)
    client = TestClient(create_app(settings, services))
    headers = {"Authorization": f"Bearer {ensure_secret(settings.api_token_path)}"}
    question = "What is the Zorblatt approach to mast cell activation?"
    held = ["Zorblatt mast cell activation"]

    models.web_queries = [held]
    chat = client.post("/chats", json={"question": question, "mode": "web"}, headers=headers).json()
    services.jobs.wait_until_idle()
    answer = client.get(f"/chats/{chat['id']}", headers=headers).json()["turns"][0]["answer"]
    assert engine.searches == []
    assert answer["web"]["confirm"] == held and answer["web"]["queries"] == []
    assert "Nothing was sent" in answer["notice"]

    models.web_findings = [finding("definitive", "A made-up answer [1].")]
    client.post(f"/chats/{chat['id']}/ask", json={"question": question, "mode": "web", "approved": held}, headers=headers)
    services.jobs.wait_until_idle()
    answer = client.get(f"/chats/{chat['id']}", headers=headers).json()["turns"][1]["answer"]
    assert engine.searches == held
    assert answer["web"]["queries"] == held and answer["web"]["confirm"] == []


def test_a_word_from_her_own_library_is_not_a_stranger(services, settings):
    from conftest import make_epub

    assert not services.library.knows_word("zorblatt")
    path = settings.books_dir / "a-made-up-herbal.epub"
    path.parent.mkdir(parents=True, exist_ok=True)
    make_epub(path, [("Zorblatt", "Zorblatt root is a made-up demulcent. " * 20)])
    assert services.library.add_book(path)["status"] == "indexed"
    assert services.library.knows_word("zorblatt") and services.library.knows_word("Zorblatt")
    assert not services.library.knows_word("testperson")
