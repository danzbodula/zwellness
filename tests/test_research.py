import pytest

from momllm.core.errors import NotAllowed
from momllm.core.research.connectors import nih_ods
from momllm.core.research.gate import check_query
from momllm.core.research.http import ResearchClient, SourceUnavailable

from conftest import FakeResponse


@pytest.mark.parametrize(
    "query",
    ["MCAS mast cell", "vitamin B12 folate", "insulin resistance", "omega-3 inflammation", "CoQ10 statins", "vitamin D3"],
)
def test_generic_topics_pass(query):
    assert check_query(query, 10) == query


@pytest.mark.parametrize(
    "query",
    [
        "ferritin 18 ng/mL",
        "TSH 2.1",
        "jane@example.com thyroid",
        "born 03/14/1961 thyroid",
        "my client has low iron",
        "patient with fatigue",
        "woman 54 years old",
        "Mrs Testperson labs",
        "one two three four five six seven eight nine ten eleven",
        "",
    ],
)
def test_patient_like_queries_are_refused(query):
    with pytest.raises(NotAllowed):
        check_query(query, 10)


def test_proposing_sends_nothing(services, research):
    services.desk.propose("MCAS mast cell")
    assert research.requests == []


def test_search_cannot_run_without_approval(services, research):
    proposal = services.desk.propose("MCAS mast cell")
    with pytest.raises(NotAllowed):
        services.desk.run(proposal["id"])
    assert research.requests == []


def test_approved_search_goes_out_word_for_word_and_is_shelved(services, research):
    proposal = services.desk.propose("mast cell", ["clinicaltrials"])
    services.desk.claim(proposal["id"])
    done = services.desk.run(proposal["id"])
    assert research.requests[0][1]["query.term"] == "mast cell"
    assert done["results"]["clinicaltrials"]["titles"] == ["Quercetin in mast cell disease"]
    book = services.library.books()[0]
    assert book["shelf"] == "Conditions"
    assert book["evidence"] == "Clinical trial registry"
    assert book["url"].startswith("https://clinicaltrials.gov/study/")


def test_approval_cannot_be_replayed(services):
    proposal = services.desk.propose("mast cell", ["clinicaltrials"])
    services.desk.claim(proposal["id"])
    with pytest.raises(NotAllowed):
        services.desk.claim(proposal["id"])


def test_every_query_is_logged(services):
    proposal = services.desk.propose("mast cell", ["clinicaltrials"])
    services.desk.claim(proposal["id"])
    services.desk.run(proposal["id"])
    assert "mast cell" in services.settings.research_log.read_text(encoding="utf-8")


def test_blocked_source_is_reported_not_worked_around(services, research):
    research.fail_hosts.add("clinicaltrials.gov")
    proposal = services.desk.propose("mast cell", ["clinicaltrials"])
    services.desk.claim(proposal["id"])
    done = services.desk.run(proposal["id"])
    assert done["results"]["clinicaltrials"]["status"] == "unavailable"
    assert len(research.requests) == 1


def test_unknown_host_is_refused(settings):
    with pytest.raises(SourceUnavailable):
        ResearchClient(settings).get("https://example.com/anything")


def test_nih_fact_sheet_is_read_despite_namespace_and_bom():
    body = (
        '﻿<?xml version="1.0" encoding="utf-8"?><Factsheet xmlns="http://tempuri.org/factsheet.xsd">'
        "<Reviewed>2026-01-06</Reviewed><URL>https://ods.od.nih.gov/factsheets/Magnesium/</URL>"
        "<Title>Magnesium</Title><Content>&lt;p&gt;Magnesium is a cofactor.&lt;/p&gt;</Content></Factsheet>"
    )

    class Client:
        def get(self, url, params=None):
            return FakeResponse(body, content_type="text/xml; charset=utf8")

    finding = nih_ods(Client(), "magnesium", 5)[0]
    assert finding.title == "Magnesium"
    assert finding.text == "Magnesium is a cofactor."
    assert finding.year == "2026"


def test_challenge_page_counts_as_unavailable():
    class Client:
        def get(self, url, params=None):
            return FakeResponse("<html>Attention Required</html>", content_type="text/html")

    with pytest.raises(SourceUnavailable):
        nih_ods(Client(), "magnesium", 5)


def test_same_waiting_search_is_proposed_once(services):
    first = services.desk.propose("berberine insulin resistance")
    again = services.desk.propose("berberine insulin resistance")
    assert again["id"] == first["id"]
    assert len(services.desk.list("waiting")) == 1
