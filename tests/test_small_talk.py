"""A greeting or a thank-you isn't a question for her library. "hello" matched six downloaded articles that happen to
hold the word, was called covered, and the model was told to answer from them. It now gets a short reply from the app:
nothing is searched, no model is asked, and in Search mode nothing leaves this PC."""

import pytest

from momllm.core.terms import is_small_talk
from test_web_answer import FakeEngine


@pytest.mark.parametrize("message", ["hello", "Hello!", "hi there", "Hey", "thanks", "Thank you!", "good morning", "ok", "test", "?", "  "])
def test_a_greeting_is_small_talk(settings, message):
    assert is_small_talk(message, settings.terms())


@pytest.mark.parametrize(
    "message",
    ["Hello, what does chamomile do?", "thanks, and the dose?", "good morning sickness remedies", "test for SIBO", "berberine", "yes", "no"],
)
def test_a_question_that_opens_with_a_greeting_is_still_a_question(settings, message):
    assert not is_small_talk(message, settings.terms())


def test_a_greeting_gets_a_short_reply_without_searching_or_asking_the_model(services, models, monkeypatch):
    searched = []
    monkeypatch.setattr(services.library, "search", lambda *a, **k: searched.append(a) or ([], False))
    result = services.answerer.ask("hello")
    assert result["answer"] == services.settings.terms().small_talk_reply
    assert searched == [] and models.chats == []
    assert result["citations"] == [] and result["notice"] == "" and result["safety_note"] == ""
    assert result["covered"] is True and result["uncited"] is False and result["dose_checks"] == []


def test_a_greeting_in_search_mode_sends_nothing(settings, models):
    from momllm.core.services import build_services

    engine = FakeEngine()
    services = build_services(settings, models, web_engine=engine)
    result = services.web.answer_for_chat("hello")
    assert engine.searches == [] and engine.fetches == [] and models.chats == []
    assert result["answer"] == settings.terms().small_talk_reply
    assert result["mode"] == "web" and result["notice"] == "" and result["web"]["queries"] == []


def test_a_real_question_still_goes_to_her_library(services, models):
    services.answerer.ask("What does chamomile do?")
    assert models.chats
