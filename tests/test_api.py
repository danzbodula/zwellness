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


def test_password_login_opens_the_routes_and_logout_closes_them(settings, services):
    from momllm.passwords import set_password

    set_password(settings, "a long enough password")
    with TestClient(create_app(settings, services)) as c:
        assert c.post("/login", json={"password": "wrong password!"}).status_code == 401
        assert c.get("/status").status_code == 401
        response = c.post("/login", json={"password": "a long enough password"})
        assert response.status_code == 200
        cookie = response.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        assert c.get("/status").status_code == 200
        c.post("/logout")
        assert c.get("/status").status_code == 401


def test_login_locks_after_repeated_wrong_passwords(settings, services):
    from momllm.api.sessions import MAX_FAILURES
    from momllm.passwords import set_password

    set_password(settings, "a long enough password")
    with TestClient(create_app(settings, services)) as c:
        for _ in range(MAX_FAILURES):
            assert c.post("/login", json={"password": "nope nope nope"}).status_code == 401
        # Even the right password waits out the lockout.
        assert c.post("/login", json={"password": "a long enough password"}).status_code == 429


def test_login_without_a_password_set_says_how_to_set_one(client):
    response = client.post("/login", json={"password": "anything at all"})
    assert response.status_code == 409
    assert "set-password" in response.json()["detail"]


def test_short_passwords_are_refused(settings):
    from momllm.passwords import set_password

    with pytest.raises(ValueError):
        set_password(settings, "short")


def test_password_is_stored_only_as_a_hash(settings):
    from momllm.passwords import set_password

    set_password(settings, "a long enough password")
    assert "a long enough password" not in (settings.secrets_dir / "app-password.json").read_text()


def test_the_app_is_public_but_its_data_needs_a_sign_in(settings, services, tmp_path):
    (tmp_path / "index.html").write_text("<title>Z Wellness</title>", encoding="utf-8")
    with TestClient(create_app(settings, services, ui=tmp_path)) as c:
        page = c.get("/")
        assert page.status_code == 200 and "Z Wellness" in page.text
        # The app is mounted last, so it never shadows a data route.
        assert c.get("/status").status_code == 401
        assert c.get("/protocols").status_code == 401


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


def test_the_approval_desk_is_gone_from_the_api(client):
    """One Search (D35): no route proposes or approves a search, and the log of what was sent is still served."""
    assert client.post("/research/proposals", json={"query": "mast cell"}).status_code in (404, 405)
    assert client.get("/research/proposals").status_code == 404
    assert client.get("/protocols/refresh/due").status_code == 404
    assert client.get("/research/sent").status_code == 200
    status = client.get("/status").json()
    assert "searches_waiting" not in status and "holistic_lean" not in status


def test_add_book_and_ask(client, services, tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, ["Valerian root calms a restless mind before sleep"])
    job = client.post("/books", json={"path": str(path)}).json()
    services.jobs.wait_until_idle()
    assert client.get(f"/jobs/{job['id']}").json()["result"]["status"] == "indexed"
    answer = client.post("/ask", json={"question": "Valerian root restless mind sleep"}).json()
    assert answer["covered"]


def test_a_sign_in_survives_a_restart(settings):
    from momllm.api.sessions import Sessions
    from momllm.passwords import set_password

    set_password(settings, "a made-up password 123")
    session = Sessions(settings).sign_in("a made-up password 123")
    restarted = Sessions(settings)
    assert restarted.valid(session)
    assert session not in settings.secrets_dir.joinpath("sessions.json").read_text(encoding="utf-8")  # only a hash
    restarted.sign_out(session)
    assert not Sessions(settings).valid(session)
