from datetime import UTC, datetime, timedelta

import pytest

from momllm.core.claims import check_claim, cited_numbers, strip_citations
from momllm.core.errors import NotAllowed
from momllm.core.library import Passage
from momllm.core.protocols import Citation, Claim, Protocol, Section, render_html, render_markdown, view


def passage(text):
    return Passage(title="Source", page="", section="", text=text, similarity=0.9, url="https://example.org/a")


def shelve(services):
    """Runs the approved searches for a build."""
    plan = services.builder.plan("mast cell")
    for proposal in plan["proposals"][:1]:
        services.desk.claim(proposal["id"])
        services.desk.run(proposal["id"])
    return plan


def test_claim_without_citation_is_flagged():
    assert check_claim("Quercetin helps.", [passage("Quercetin")]) == ["no_citation"]


def test_dose_must_appear_in_the_cited_passage():
    passages = [passage("quercetin 500 mg daily")]
    assert check_claim("Quercetin 500 mg daily [1].", passages) == []
    assert check_claim("Quercetin 2000 mg daily [1].", passages) == ["dose_not_in_source: 2000 mg"]


def test_invented_citation_number_counts_as_no_citation():
    assert check_claim("Quercetin helps [9].", [passage("Quercetin")]) == ["no_citation"]


def test_comma_citations_are_understood():
    assert cited_numbers("Quercetin helps [1, 3].", 3) == [1, 3]
    assert cited_numbers("Quercetin helps [1][2].", 3) == [1, 2]


def test_citations_are_removed_when_there_are_no_passages():
    assert strip_citations("Use nettle [1]. Rest [1, 2].") == "Use nettle. Rest."


def test_section_with_nothing_useful_says_so(services, models):
    plan = shelve(services)
    models.reply = "NOTHING USEFUL"
    protocol = services.builder.write(plan["build_id"])
    assert all(not s.claims for s in protocol.sections)


def test_planning_sends_nothing(services, research):
    plan = services.builder.plan("insulin resistance")
    assert len(plan["proposals"]) == len(services.settings.protocols.searches)
    assert research.requests == []


def test_protocol_is_written_as_a_draft_with_sources(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    protocol = services.builder.write(plan["build_id"])
    assert protocol.status == "draft"
    claims = [c for s in protocol.sections for c in s.claims]
    assert claims and claims[0].citations[0].url.startswith("https://clinicaltrials.gov/")
    assert claims[0].flags == []


def test_protocols_are_written_by_the_writer_model(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    services.builder.write(plan["build_id"])
    assert set(models.roles) == {"writer"}


def test_answers_stay_on_the_chat_model(services, models):
    services.memory.add(correct="Prefer cold infusions", topic="marshmallow")
    models.scripted_calls = []
    services.answerer.ask("marshmallow")
    assert models.roles == []  # answers go through the agent's chat turn, which is always the chat model


def test_same_page_cited_twice_is_listed_once(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1][1]."
    protocol = services.builder.write(plan["build_id"])
    claim = next(c for s in protocol.sections for c in s.claims)
    assert len(claim.citations) == 1


def test_uncovered_section_says_so(services):
    plan = services.builder.plan("mast cell")
    protocol = services.builder.write(plan["build_id"])
    assert all("didn't cover" in s.note for s in protocol.sections)


def test_article_format_has_numbered_sections_and_sources():
    protocol = Protocol(
        name="lyme",
        title="Lyme: Functional Protocol",
        topic="lyme",
        sections=[
            Section(heading="Root-cause framework", claims=[Claim(text="A claim [1].", flags=["no_citation"])])
        ],
    )
    article = render_markdown(protocol)
    assert "## 1. Root-cause framework" in article
    assert "- A claim." in article
    assert "**Check:** no_citation" in article


def test_html_loads_nothing_from_outside():
    protocol = Protocol(name="a", title="<b>A</b>", topic="a")
    page = render_html(protocol)
    assert "<script" not in page and "<link" not in page
    assert "&lt;b&gt;" in page


def test_saving_is_refused_while_claims_are_flagged(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 9000 mg daily [1]."
    protocol = services.builder.write(plan["build_id"])
    with pytest.raises(NotAllowed):
        services.protocols.keep(protocol.name)
    assert services.protocols.keep(protocol.name, accept_flags=True).status == "saved"


def test_nothing_enters_the_library_without_her_yes(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    protocol = services.builder.write(plan["build_id"])
    assert services.protocols.list() == []
    assert [p.name for p in services.protocols.drafts()] == [protocol.name]
    services.protocols.keep(protocol.name)
    assert [p.name for p in services.protocols.list()] == [protocol.name]
    assert services.protocols.drafts() == []


def test_model_can_only_make_drafts(services, models):
    models.scripted_calls = [
        {"id": "1", "function": {"name": "fp_save", "arguments": '{"name": "My Idea", "content": "- A claim"}'}}
    ]
    services.answerer.ask("Save this")
    assert services.protocols.list() == []
    assert services.protocols.drafts()[0].name == "my-idea"


def test_drafts_are_not_used_as_guidance(services, models):
    services.protocols.save_draft(Protocol(name="mcas", title="MCAS", topic="mcas"))
    models.scripted_calls = [{"id": "1", "function": {"name": "fp_protocols", "arguments": '{"name": "mcas"}'}}]
    services.answerer.ask("What is in the mcas protocol")
    assert not any("Protocol: MCAS" in m.get("content", "") for m in models.chats[-1])


def test_discarding_a_draft_leaves_the_saved_version(services):
    services.protocols.save_draft(Protocol(name="mcas", title="MCAS", topic="mcas"))
    services.protocols.keep("mcas")
    services.protocols.save_draft(Protocol(name="mcas", title="MCAS", topic="mcas", version=2))
    services.protocols.discard("mcas")
    assert services.protocols.get("mcas").version == 1


def saved_protocol(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    protocol = services.builder.write(plan["build_id"])
    return services.protocols.keep(protocol.name)


def age(services, name, days):
    old = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
    services.protocols.mark_researched(name, old)


def test_saved_protocol_remembers_its_searches(services, models):
    protocol = saved_protocol(services, models)
    assert protocol.searches == ["mast cell"]
    assert protocol.last_researched


def test_protocol_comes_due_after_a_month(services, models):
    protocol = saved_protocol(services, models)
    assert services.builder.due() == []
    age(services, protocol.name, 31)
    assert [p.name for p in services.builder.due()] == [protocol.name]


def test_refresh_needs_approval_like_any_search(services, models, research):
    protocol = saved_protocol(services, models)
    sent = len(research.requests)
    plan = services.builder.plan_refresh(protocol.name)
    assert [p["query"] for p in plan["proposals"]] == ["mast cell"]
    assert plan["proposals"][0]["status"] == "waiting"
    assert len(research.requests) == sent


def test_refresh_with_nothing_new_changes_nothing(services, models):
    protocol = saved_protocol(services, models)
    age(services, protocol.name, 31)
    plan = services.builder.plan_refresh(protocol.name)
    result = services.builder.finish_refresh(plan["build_id"])
    assert result == {"protocol": protocol.name, "new_sources": 0, "changes": [], "draft": False}
    assert services.builder.due() == []
    assert services.protocols.drafts() == []


def test_refresh_with_new_research_makes_a_draft_showing_changes(services, models, tmp_path):
    protocol = saved_protocol(services, models)
    plan = services.builder.plan_refresh(protocol.name)
    page = tmp_path / "new.txt"
    page.write_text("New mast cell research on stinging nettle for root causes and mechanisms in mast cell disease.")
    services.library.add_book(page, shelf="Conditions", label="other")
    models.reply = "- Nettle was studied in mast cell disease [1]."

    result = services.builder.finish_refresh(plan["build_id"])

    assert result["draft"] and result["new_sources"] == 1
    assert any(c.startswith("New: Nettle") for c in result["changes"])
    assert services.protocols.is_draft(protocol.name)
    assert services.protocols.list()[0].version == 1  # the saved copy waits for her yes


def test_disagreement_remembers_and_proposes_alternatives(services, models, research):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    protocol = services.builder.write(plan["build_id"])
    sent = len(research.requests)

    result = services.builder.disagree(protocol.name, "Quercetin is too harsh, look at gentler options")

    assert [p["query"] for p in result["proposals"]] == models.alternatives
    assert len(research.requests) == sent  # alternatives wait for approval
    assert "gentler" in services.memory.list()[0]["correct"]
    with pytest.raises(NotAllowed):
        services.protocols.keep(protocol.name, accept_flags=True)


def test_unsafe_alternative_searches_are_dropped(services, models):
    plan = shelve(services)
    protocol = services.builder.write(plan["build_id"])
    models.alternatives = ["ferritin 18 ng/mL", "low histamine diet"]
    result = services.builder.disagree(protocol.name, "Try something else")
    assert [p["query"] for p in result["proposals"]] == ["low histamine diet"]


def test_revision_keeps_the_old_version_and_applies_her_objection(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    protocol = services.builder.write(plan["build_id"])
    services.builder.disagree(protocol.name, "Quercetin is too harsh", "Root causes")

    revised = services.builder.revise(protocol.name)

    assert revised.version == 2
    assert revised.status == "draft"
    assert services.protocols.versions(protocol.name) == [1]
    sent = [chat[-1]["content"] for chat in models.chats]
    assert any("She rejected the earlier version: Quercetin is too harsh" in text for text in sent)


def test_summary_rests_on_the_articles_own_points(services, models):
    plan = shelve(services)
    models.reply = "- **Quercetin**: Mast cell quercetin 500 mg daily was studied in adults [1]."
    protocol = services.builder.write(plan["build_id"])
    assert protocol.summary, "an article with cited points gets a Summary"
    first = protocol.summary[0]
    assert first.citations  # carried over from the point it cites
    assert not first.flags  # its 500 mg is in that point


def test_summary_dose_not_in_its_points_is_flagged(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    sections = [s for s in [services.builder._write_section("mast cell", services.settings.protocols.sections[0])]]
    models.reply = "- **Quercetin**: take 2000 mg [1]."
    summary = services.builder._glance(sections)
    assert any(f.startswith("dose_not_in_source") for f in summary[0].flags)


def test_view_numbers_sources_once_and_lays_out_tables():
    from momllm.core.protocols import Citation, Claim, Section, view

    pubmed = Citation(title="[Molecular mechanisms of insulin resistance].", url="https://pubmed.ncbi.nlm.nih.gov/1/",
                      evidence="Peer-reviewed literature")  # fmt: skip
    book = Citation(title="Culpeper's Complete Herbal", page="57", evidence="Her reference book")
    protocol = Protocol(name="ir", title="IR", topic="ir", sections=[
        Section(heading="Herbs and supplements", claims=[
            Claim(text="**Berberine**: 500 mg twice daily with meals [1]", citations=[pubmed, pubmed]),
            Claim(text="**Cinnamon**: 3-6 g daily [2]", citations=[book]),
        ]),
        Section(heading="Root-cause framework", claims=[Claim(text="Inflammation drives it [1]", citations=[pubmed])]),
    ])  # fmt: skip
    shown = view(protocol, {"Herbs and supplements"})
    assert shown["sources"][0]["title"] == "Molecular mechanisms of insulin resistance."  # brackets gone
    assert len(shown["sources"]) == 2  # the same page twice is one source
    herbs, causes = shown["sections"]
    assert herbs["layout"] == "table" and causes["layout"] == "list"
    assert herbs["points"][0]["label"] == "Berberine"
    assert herbs["points"][0]["dose"] == "500 mg twice daily"
    assert herbs["points"][0]["sources"] == [1]
    assert causes["points"][0]["sources"] == [1]  # numbered once across the whole article
    assert shown["mix"]["research"] == 1 and shown["mix"]["yours"] == 1


def test_agent_can_read_the_library(services, models):
    services.protocols.save_draft(Protocol(name="mcas", title="MCAS", topic="mcas"))
    services.protocols.keep("mcas")
    models.scripted_calls = [
        {"id": "1", "function": {"name": "fp_protocols", "arguments": '{"name": "mcas"}'}}
    ]
    services.answerer.ask("What is in the mcas protocol")
    assert any("Protocol: MCAS" in m.get("content", "") for m in models.chats[-1])


def test_agent_loop_stops_at_the_step_limit(services, models):
    call = {"id": "1", "function": {"name": "fp_protocols", "arguments": "{}"}}
    models.scripted_calls = [call] * 50
    result = services.answerer.ask("Anything at all")
    assert len(models.scripted_calls) == 50 - services.settings.agent.max_steps
    assert result["answer"]


def test_model_research_request_only_records_it(services, models, research):
    models.scripted_calls = [
        {"id": "1", "function": {"name": "fp_protocol", "arguments": '{"query": "mast cell"}'}}
    ]
    result = services.answerer.ask("Anything at all")
    assert result["research_requests"] == ["mast cell"]
    assert research.requests == []


def test_dismissed_search_leaves_the_queue_and_is_never_sent(services, research):
    plan = services.builder.plan("mast cell")
    first = plan["proposals"][0]["id"]
    services.desk.dismiss(first)
    assert first not in [p["id"] for p in services.desk.list("waiting")]
    assert services.desk.get(first)["status"] == "dismissed"
    with pytest.raises(NotAllowed):
        services.desk.claim(first)
    assert research.requests == []


def test_unfinished_build_stays_listed_until_written(services, models):
    plan = shelve(services)
    builds = services.builder.open_builds()
    assert [b["build_id"] for b in builds] == [plan["build_id"]]
    assert builds[0]["kind"] == "protocol" and builds[0]["done"] == 1
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    services.builder.write(plan["build_id"])
    assert services.builder.open_builds() == []


def test_set_aside_build_dismisses_its_searches(services):
    plan = services.builder.plan("mast cell")
    services.builder.set_aside(plan["build_id"])
    assert services.builder.open_builds() == []
    assert services.desk.list("waiting", plan["build_id"]) == []


def test_disagreement_build_closes_when_revised(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    name = services.builder.write(plan["build_id"]).name
    result = services.builder.disagree(name, "lean on diet first")
    assert any(b["build_id"] == result["build_id"] and b["kind"] == "disagree" for b in services.builder.open_builds())
    services.builder.revise(name)
    assert services.builder.open_builds() == []


def test_bracketed_title_keeps_its_link_whole():
    citation = {"title": "[Molecular mechanisms of insulin resistance].", "url": "https://pubmed.ncbi.nlm.nih.gov/1/", "evidence": "Peer-reviewed"}
    protocol = Protocol(name="x", title="X", topic="x", sections=[Section(heading="H", claims=[Claim(text="A point [1]", citations=[citation])])])
    assert "[Molecular mechanisms of insulin resistance.](https://pubmed.ncbi.nlm.nih.gov/1/)" in render_markdown(protocol)


def test_a_point_that_names_a_product_is_flagged(services):
    flags = services.builder._product_flags("**Magnesium**: Brain Calm Magnesium at night helps sleep [2].")
    assert flags == ["names_product: Brain Calm Magnesium"]  # the longer name only
    assert services.builder._product_flags("**Magnesium**: glycinate at night helps sleep [2].") == []


def test_the_writer_is_released_after_a_protocol(services, models):
    released = []
    models.release = released.append
    plan = shelve(services)
    models.reply = "- **Quercetin**: Mast cell quercetin 500 mg daily was studied in adults [1]."
    services.builder.write(plan["build_id"])
    assert released == ["writer"]


def test_points_split_into_target_dose_and_caution_columns():
    from momllm.core.protocols import split_parts

    text, parts = split_parts("Lowers glucose and lipids. Dose: 500 mg twice daily. Watch out: stacks with metformin.")
    assert text == "Lowers glucose and lipids"
    assert parts == {"dose": "500 mg twice daily", "caution": "stacks with metformin"}
    assert split_parts("Rises years before glucose. Target: 2–6 µIU/mL")[1] == {"target": "2–6 µIU/mL"}
    assert split_parts("A plain point with no parts")[1] == {}


def test_sections_take_their_layout_and_columns_from_the_settings():
    from momllm.config import load_settings

    settings = load_settings("dev").protocols
    cite = Citation(title="A made-up source", evidence="Holistic practitioner source")
    protocol = Protocol(name="x", title="X", topic="x", sections=[
        Section(heading="The picture", claims=[Claim(text="It starts **early** [1]", citations=[cite])]),
        Section(heading="First steps", claims=[Claim(text="**Walk after meals**: muscle takes up glucose [1]", citations=[cite])]),
        Section(heading="Herbs and supplements", claims=[
            Claim(text="**Berberine**: bitter and cooling. Dose: 500 mg with meals. Watch out: not in pregnancy [1]", citations=[cite])]),
    ])  # fmt: skip
    shown = {s["heading"]: s for s in view(protocol, settings.table_sections(), settings.by_heading())["sections"]}
    assert shown["The picture"]["layout"] == "prose"
    assert shown["First steps"]["layout"] == "steps"
    herbs = shown["Herbs and supplements"]
    assert herbs["layout"] == "table" and herbs["columns"][2] == "Dose"
    point = herbs["points"][0]
    assert (point["label"], point["dose"], point["caution"]) == ("Berberine", "500 mg with meals", "not in pregnancy")


def test_a_watch_out_without_a_harm_goes_back_into_the_text():
    cite = Citation(title="A made-up source", evidence="Holistic practitioner source")
    protocol = Protocol(name="x", title="X", topic="x", sections=[Section(heading="Herbs and supplements", claims=[
        Claim(text="**Melatonin**: an antioxidant. Watch out: use beyond sleep support [1]", citations=[cite]),
        Claim(text="**Berberine**: lowers glucose. Watch out: stacks with metformin [1]", citations=[cite]),
    ])])  # fmt: skip
    points = view(protocol, {"Herbs and supplements"})["sections"][0]["points"]
    assert points[0]["caution"] == "" and "use beyond sleep support" in points[0]["text"]
    assert points[1]["caution"] == "stacks with metformin"


def test_off_topic_passages_are_dropped_and_drug_changes_flagged():
    from momllm.core.builder import medication_flags, on_topic
    from momllm.core.library import Passage

    def passage(text: str) -> Passage:
        return Passage(title="A made-up page", page="", section="", text=text, similarity=1.0)

    kept = on_topic([passage("Acne and sebum."), passage("Insulin rises first."), passage("Fasting insulin test.")],
                    "insulin resistance")  # fmt: skip
    assert [p.text for p in kept] == ["Insulin rises first.", "Fasting insulin test."]
    assert medication_flags("Often used to taper off metformin after a few days") == ["changes_medication"]
    assert medication_flags("Lowers glucose alongside a low-carb diet") == []


def test_a_question_about_a_protocol_is_answered_from_it(services, models):
    plan = shelve(services)
    models.reply = "- Mast cell quercetin 500 mg daily was studied in adults [1]."
    protocol = services.builder.write(plan["build_id"])
    models.reply = "**Quercetin** is in it because it calms mast cells [1].\n\n**Safety and evidence**\n- **Interaction**: a made-up caution [1]"
    answer = services.answerer.ask_protocol(protocol.name, "Why is quercetin in this?")
    prompt = models.chats[-1][-1]["content"]
    assert "<protocol>" in prompt and "quercetin" in prompt.lower() and '<passage number="1"' in prompt
    assert answer["citations"][0]["number"] == 1
    assert answer["citations"][0]["url"].startswith("https://clinicaltrials.gov/")  # the same source 1 as the page
    assert answer["safety_note"].startswith("- **Interaction**")
