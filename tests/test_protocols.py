from datetime import UTC, datetime, timedelta

import pytest

from momllm.core.claims import check_claim, cited_numbers, strip_citations
from momllm.core.errors import NotAllowed
from momllm.core.library import Passage
from momllm.core.protocols import Claim, Protocol, Section, render_html, render_markdown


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
    services.builder.disagree(protocol.name, "Quercetin is too harsh", "Root-cause framework")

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
    assert protocol.summary, "an article with cited points gets an At a glance summary"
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
