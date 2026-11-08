"""Answer reviews: a check run on practice data, graded Good or Bad on the Review page."""

import json

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.core.errors import AppError, NotFound
from momllm.core.reviews import ReviewStore


def write_run(folder, run_id="rv-20261108-test"):
    folder.mkdir(parents=True, exist_ok=True)
    run = {"id": run_id, "label": "A made-up check", "created_at": "2026-11-08T18:00:00+00:00", "items": [
        {"id": "q1", "kind": "compare", "question": "A made-up question?", "answer": "An answer [1].", "safety_note": "",
         "sources": ["[1] A made-up source"], "reference": "Claude's answer.", "notes": "Close.",
         "scores": {"claude_likeness": 6, "scannability": 7, "substance": 5, "constitution": 6}},
        {"id": "q2", "kind": "herb", "question": "Another?", "answer": "Another answer.", "safety_note": "", "sources": [],
         "reference": "Claude again.", "notes": "", "scores": {"claude_likeness": 4, "scannability": 5, "substance": 3}},
    ]}  # fmt: skip
    (folder / f"{run_id}.json").write_text(json.dumps(run), encoding="utf-8")


def test_a_review_is_listed_with_its_averages_and_graded(tmp_path):
    folder = tmp_path / "reviews"
    write_run(folder)
    store = ReviewStore(folder)
    listed = store.list()[0]
    assert listed["averages"] == {"claude_likeness": 5.0, "scannability": 6.0, "substance": 4.0, "constitution": 6.0}
    store.grade("rv-20261108-test", "q1", "bad", "The table is missing the key test.")
    assert store.list()[0]["graded"] == 1
    assert ReviewStore(folder).get("rv-20261108-test")["grades"]["q1"]["note"].startswith("The table")
    with pytest.raises(AppError):
        store.grade("rv-20261108-test", "q1", "maybe")
    with pytest.raises(NotFound):
        store.grade("rv-20261108-test", "q9", "good")
    with pytest.raises(NotFound):
        store.get("../secrets")


def test_reviews_are_reachable_through_the_api(settings, services):
    write_run(services.settings.data_root / "index" / "reviews")
    with TestClient(create_app(settings, services)) as client:
        client.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        assert client.get("/reviews").json()[0]["items"] == 2
        assert client.put("/reviews/rv-20261108-test/items/q2", json={"grade": "good"}).json()["grade"] == "good"
