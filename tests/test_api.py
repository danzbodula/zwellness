import pytest
from fastapi.testclient import TestClient

from conftest import make_pdf, scan_and_wait
from momllm.api.app import create_app


@pytest.fixture
def client(settings, services):
    with TestClient(create_app(settings, services)) as c:
        c.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        yield c


@pytest.mark.parametrize(
    "method, path",
    [("GET", "/status"), ("GET", "/notes"), ("GET", "/books"), ("POST", "/notes/scan"), ("POST", "/ask")],
)
def test_every_route_needs_the_token(settings, services, method, path):
    with TestClient(create_app(settings, services)) as c:
        assert c.request(method, path).status_code == 401
        assert c.request(method, path, headers={"Authorization": "Bearer wrong"}).status_code == 401


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_docs_are_off_because_they_load_from_a_cdn(client, path):
    assert client.get(path).status_code == 404


def test_summarize_is_refused_until_reviewed(client, services):
    note_id = scan_and_wait(services)
    response = client.post(f"/notes/{note_id}/summarize")
    assert response.status_code == 409
    assert "hasn't been reviewed" in response.json()["detail"]


def test_full_note_flow(client, services):
    note_id = scan_and_wait(services)
    assert client.get(f"/notes/{note_id}").json()["status"] == "transcribed"
    assert client.put(f"/notes/{note_id}/transcription", json={"text": "Reviewed"}).status_code == 200
    job = client.post(f"/notes/{note_id}/summarize").json()
    services.jobs.wait_until_idle()
    assert client.get(f"/jobs/{job['id']}").json()["state"] == "done"
    note = client.get(f"/notes/{note_id}").json()
    assert note["status"] == "summarized"
    assert client.get("/notes", params={"category": "Intake"}).json()[0]["id"] == note_id


def test_image_is_served_for_side_by_side_review(client, services):
    note_id = scan_and_wait(services)
    assert client.get(f"/notes/{note_id}/image").content == b"fake image bytes"


def test_missing_note_is_a_404(client):
    assert client.get("/notes/n-000000000000").status_code == 404


def test_status_has_counts_and_no_content(client, services):
    note_id = scan_and_wait(services)
    client.put(f"/notes/{note_id}/transcription", json={"text": "SECRET-CONTENT"})
    response = client.get("/status")
    assert response.json()["notes"]["reviewed"] == 1
    assert "SECRET-CONTENT" not in response.text


def test_quick_search_flow_over_the_api(client, services):
    proposal = client.post("/research/proposals", json={"query": "mast cell", "sources": ["clinicaltrials"]}).json()
    assert client.get(f"/research/proposals/{proposal['id']}").json()["status"] == "waiting"
    client.post(f"/research/proposals/{proposal['id']}/approve")
    services.jobs.wait_until_idle()
    done = client.get(f"/research/proposals/{proposal['id']}").json()
    assert done["status"] == "done"
    assert done["results"]["clinicaltrials"]["status"] == "ok"


def test_add_book_and_ask(client, services, tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, ["Valerian root calms a restless mind before sleep"])
    job = client.post("/books", json={"path": str(path)}).json()
    services.jobs.wait_until_idle()
    assert client.get(f"/jobs/{job['id']}").json()["result"]["status"] == "indexed"
    answer = client.post("/ask", json={"question": "Valerian root restless mind sleep"}).json()
    assert answer["covered"]
