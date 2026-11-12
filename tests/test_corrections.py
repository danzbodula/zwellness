"""REVIEW.md finding 3: her corrections apply where they should, stay off unrelated questions, and each one used is
shown to her in its own words. Made-up corrections only."""

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.core.research.web_answer import WebFinding, WebSource

KAVA = "Remember that kava is not for clients on SSRIs"


@pytest.fixture
def client(settings, services):
    with TestClient(create_app(settings, services)) as c:
        c.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        yield c


@pytest.mark.parametrize(
    ("topic", "correct", "question"),
    [
        ("NAC", "Start NAC at 600 mg once a day", "What dose of NAC for PCOS?"),
        ("SJW", "Not with any antidepressant", "Can SJW go with an SSRI?"),
        ("", KAVA, "Is kava safe for anxiety?"),
        ("liquorice", "Limit it to six weeks", "How long can a client stay on licorice?"),
        ("adrenal", "Check morning cortisol first", "Which herbs support the adrenals?"),
        ("kava anxiety", "Never suggest kava with sertraline", "Is kava useful for anxiety"),
        # An abbreviation and its full name are one subject when config\terms.toml groups them.
        ("SJW", "Not with any antidepressant", "Can St John's wort go with an SSRI?"),
        ("St. John’s wort", "Not with any antidepressant", "Is SJW safe with sertraline?"),
        ("", "Never suggest Saint John's wort with an SSRI", "sjw dose for low mood"),
    ],
)
def test_a_correction_applies_to_a_natural_follow_up(services, topic, correct, question):
    saved = services.memory.add(correct=correct, topic=topic)
    assert [c["id"] for c in services.memory.relevant(question)] == [saved["id"]]


@pytest.mark.parametrize(
    ("topic", "correct", "question"),
    [
        # "Something's wrong" saves the whole question as the topic; "what" once tied it to every "what" question.
        ("What dose of kava is safe for anxiety?", "Not with SSRIs", "What does a low histamine diet involve?"),
        ("", KAVA, "What does a low histamine diet involve?"),
        ("", "Start quercetin low and build up slowly", "What does a low histamine diet involve?"),
        ("", "Start herbs low and build up slowly with sensitive patients", "insulin resistance herbs and supplements"),
        ("quercetin mast cell", "Always start quercetin low", "insulin resistance Herbs and supplements"),
        # A grouped name is one subject, not its separate words: "John" and "wort" alone don't call it up.
        ("St John's wort", "Not with any antidepressant", "Which wort herbs did John Gerard write about?"),
    ],
)
def test_a_correction_stays_off_an_unrelated_question(services, topic, correct, question):
    services.memory.add(correct=correct, topic=topic)
    assert services.memory.relevant(question) == []


def test_a_chat_answer_shows_the_text_of_each_correction_it_used(services, models):
    saved = services.memory.add(correct=KAVA)
    result = services.answerer.ask("Is kava safe for anxiety?")
    assert KAVA in models.chats[-1][0]["content"]
    assert result["corrections"] == [{"id": saved["id"], "correct": KAVA}]
    assert result["corrections_applied"] == [saved["id"]]
    assert services.answerer.ask("What does a low histamine diet involve?")["corrections"] == []


def test_a_search_answer_shows_her_corrections_beside_it_and_research_never_sees_them(client, services, models, monkeypatch):
    saved = services.memory.add(correct=KAVA)
    page = WebSource(number=1, title="A made-up page", url="https://example.org/a", text="Text", site="", category="holistic", evidence="Holistic")
    finding = WebFinding(answer="Kava calms [1].", verdict="definitive", sources=[page])
    seen: list[str] = []

    def answer_for_chat(question: str, approved=None, step=None) -> dict:
        seen.append(question)
        return services.web._chat_answer(finding, question)

    monkeypatch.setattr(services.web, "answer_for_chat", answer_for_chat)
    chat = client.post("/chats", json={"question": "Is kava safe for anxiety?", "mode": "web"}).json()
    services.jobs.wait_until_idle()
    answer = client.get(f"/chats/{chat['id']}").json()["turns"][-1]["answer"]
    assert seen == ["Is kava safe for anxiety?"]  # the question and nothing else reached research
    assert answer["corrections"] == [{"id": saved["id"], "correct": KAVA}]
    assert answer["corrections_applied"] == []  # Search's model never saw it, so the answer doesn't claim it did
    assert not any(KAVA in m["content"] for chat_ in models.chats for m in chat_)
