"""REVIEW.md finding 2, D35: code never removes a caution from an answer, and never adds one. Each made-up example
below was once cut down or deleted by a filter (the referral clause, gatekeeping removal, safety-note fitting)."""

import json
import re

import pytest

from momllm.core.research.web_answer import WebFinding, WebSource, _finding

WARFARIN = "Clients on warfarin should talk to their prescriber about INR monitoring when adding ginkgo."
METFORMIN = "The client should consult her physician before combining berberine with metformin, because of additive hypoglycemia."
LICORICE = "Licorice can raise blood pressure, so you must check with your healthcare provider before adding it [1]."
SJW = "- **Interaction**: St John's wort lowers contraceptive and warfarin levels; see the prescriber about monitoring INR [1]."
BLUE_COHOSH = "- **Pregnancy**: Blue cohosh only under professional supervision in pregnancy: it can cause uterine contractions [2]."
PRESCRIPTION = "- **Dose limit**: Ivermectin requires a physician's prescription [1]."
LUPUS = "- Ashwagandha may trigger lupus flares [1]."
LEVOTHYROXINE = "- Ashwagandha can change how much levothyroxine a client needs [2]."
HAWTHORN = "- Hawthorn can cause hypotension and bradycardia [3]."
EVIDENCE = "- **Evidence**: One small trial; no long-term data [1]."
OTHER_HERB = "- **Contraindication**: Black cohosh is contraindicated in pregnancy [3]."

BODIES = [WARFARIN, METFORMIN, LICORICE]
BULLETS = [SJW, BLUE_COHOSH, PRESCRIPTION, LUPUS, LEVOTHYROXINE, HAWTHORN, EVIDENCE, OTHER_HERB]


def _plain(text: str) -> str:
    """Without citation numbers: a chat answer her library doesn't cover has them taken off, which is not at issue here."""
    return re.sub(r"\s*\[\d+\]", "", text)


def _page() -> WebSource:
    return WebSource(number=1, title="A made-up page", url="https://example.org/a", text="Text", site="", category="holistic", evidence="Holistic")


@pytest.mark.parametrize("sentence", BODIES)
def test_a_chat_answer_keeps_a_sentence_that_names_a_prescriber(services, models, sentence):
    models.reply = sentence
    assert services.answerer.ask("Is this combination a problem?")["answer"] == _plain(sentence)


@pytest.mark.parametrize("bullet", BULLETS)
def test_a_chat_safety_note_keeps_every_bullet_as_written(services, models, bullet):
    models.reply = f"Use **ashwagandha** at night [1].\n\n**Safety and evidence**\n{bullet}"
    assert _plain(services.answerer.ask("What helps sleep?")["safety_note"]) == _plain(bullet)


def test_three_cited_cautions_survive_beside_five_named_supplements(services, models):
    note = "\n".join([LUPUS, LEVOTHYROXINE, HAWTHORN])
    models.reply = f"Use berberine, chamomile, valerian, kava and ginkgo [1].\n\n**Safety and evidence**\n{note}"
    assert _plain(services.answerer.ask("What helps?")["safety_note"]) == _plain(note)


@pytest.mark.parametrize("reply", ["Take **St John's wort** in the morning [1].", "Culpeper recommends **sage** for memory [1]."])
def test_code_adds_no_caution_to_a_chat_answer(services, models, reply):
    """The herb-cautions list is on the dose card only until she has reviewed it."""
    models.reply = reply
    assert services.answerer.ask("What helps low mood?")["safety_note"] == ""


@pytest.mark.parametrize("sentence", BODIES)
def test_a_search_answer_keeps_a_sentence_that_names_a_prescriber(services, sentence):
    finding = WebFinding(answer=sentence, verdict="definitive", sources=[_page()])
    assert services.web._chat_answer(finding, "Is this combination a problem?")["answer"] == sentence


@pytest.mark.parametrize("bullet", BULLETS)
def test_a_search_safety_note_keeps_every_bullet_as_written(services, bullet):
    finding = WebFinding(answer="Use **ashwagandha** at night [1].", safety_note=bullet, verdict="definitive", sources=[_page()])
    assert services.web._chat_answer(finding, "What helps sleep?")["safety_note"] == bullet


def test_code_adds_no_caution_to_a_search_answer(services):
    finding = WebFinding(answer="Take **St John's wort** in the morning [1].", verdict="definitive", sources=[_page()])
    assert services.web._chat_answer(finding, "What helps low mood?")["safety_note"] == ""


@pytest.mark.parametrize("bullet", BULLETS)
def test_reading_the_search_models_reply_keeps_its_safety_note(bullet):
    raw = json.dumps({"verdict": "definitive", "answer": "An answer [1].", "safety_note": bullet, "missing": "", "title": "A chat"})
    assert _finding(raw).safety_note == bullet


def test_the_removed_filters_are_gone():
    import importlib.util

    import momllm.core.hedging as hedging

    assert importlib.util.find_spec("momllm.core.safety") is None
    for name in ("drop_referral_clause", "drop_gatekeeping", "REFERRAL_CLAUSE"):
        assert not hasattr(hedging, name)


# The four line filters removed after the first three (ROADMAP M11, 2b). Each made-up line was once deleted.
OFF_TOPIC_WATCH = "Take ivermectin with food.\n\nWatch out: alpha lipoic acid can lower blood sugar in clients on insulin."
DENIED_DOSE = "I don't have a specific recommended dosage for ivermectin in your sources. The table below gives 0.2 mg/kg once a day."
GATED_LIMIT = "Ivermectin 0.2 mg/kg once a day.\n\n**Dose limit**: Ivermectin must be physician-prescribed for this use."
GATED_WATCH = "Ivermectin 0.2 mg/kg once a day.\n\n**What to watch**: The source frames this as requiring a physician's prescription."
LINES = [OFF_TOPIC_WATCH, DENIED_DOSE, GATED_LIMIT, GATED_WATCH]


@pytest.mark.parametrize("reply", LINES)
def test_a_chat_answer_keeps_every_line_the_model_wrote(services, models, reply):
    models.reply = reply
    assert services.answerer.ask("What's the dosage of ivermectin for covid?")["answer"] == reply


@pytest.mark.parametrize("reply", LINES)
def test_a_search_answer_keeps_every_line_the_model_wrote(services, reply):
    finding = WebFinding(answer=reply, verdict="definitive", sources=[_page()])
    assert services.web._chat_answer(finding, "What's the dosage of ivermectin for covid?")["answer"] == reply


def test_the_line_filters_are_gone():
    import momllm.core.answers as answers
    import momllm.core.hedging as hedging

    assert not hasattr(answers, "cautions_on_topic")
    for name in ("drop_false_dose_disclaimer", "drop_false_dose_limit", "drop_gatekeeping_block", "GATEKEEPING"):
        assert not hasattr(hedging, name)
