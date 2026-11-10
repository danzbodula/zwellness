"""The smaller findings of REVIEW.md (16): a date read as a lab value, a decimal comma read as a thousands
separator, and a route error whose message reached the log."""

import logging

import pytest
from fastapi.testclient import TestClient

from momllm.api.app import create_app
from momllm.core.answers import marker_value
from momllm.core.labs import position


@pytest.mark.parametrize(
    "text, expected",
    [
        ("tsh on 3/14", None),  # a date, not a TSH of 3
        ("tsh from 2026-11-10", None),
        ("tsh 12/14 was fine", None),
        ("tsh on 3/14 was 4.2", None),  # the value isn't right after the name, so no comparison is stated
        ("tsh of 3.1", 3.1),
        ("ferritin 22", 22.0),
        ("a tsh of 3.", 3.0),
        ("ferritin: 22, tsh 2", 22.0),
    ],
)
def test_a_date_after_a_marker_is_not_its_value(text, expected):
    assert marker_value(text, ["tsh", "ferritin"] if text.startswith("ferritin") else ["tsh"]) == expected


@pytest.mark.parametrize(
    "value, reference, expected",
    [
        ("4,5", "0.5-2.0", "high"),  # four and a half, as a European report writes it
        ("4,5", "40-50", "low"),  # and never 45
        ("1,2", "0,5-2,0", "in range"),
        ("1,200", "100-900", "high"),  # a comma before three digits is still a thousand
        ("12,500", "4,000-11,000", "high"),
    ],
)
def test_a_decimal_comma_is_a_decimal(value, reference, expected):
    assert position(value, reference) == expected


def test_a_handout_keeps_a_dose_written_with_or_without_its_comma():
    from momllm.core.hedging import drop_untraced_doses

    assert drop_untraced_doses("Take 1000 mg a day.", "Vitamin C 1,000 mg daily [1].") == "Take 1000 mg a day."
    assert drop_untraced_doses("Take 1,000 mg a day.", "Vitamin C 1000 mg daily [1].") == "Take 1,000 mg a day."


def test_a_route_error_is_logged_by_its_kind_only(settings, services, monkeypatch, caplog):
    def broken() -> dict:
        raise ValueError("could not read 'Maria Lopez ferritin 9'")

    monkeypatch.setattr(services, "status", broken)
    with TestClient(create_app(settings, services)) as client, caplog.at_level(logging.DEBUG):
        client.headers["Authorization"] = f"Bearer {settings.api_token_path.read_text()}"
        response = client.get("/status")
    assert response.status_code == 500
    assert "Maria" not in response.text and response.json()["detail"]
    logged = "\n".join(f"{r.getMessage()}\n{r.exc_text or ''}\n{r.exc_info or ''}" for r in caplog.records)
    assert "ValueError" in logged and "/status" in logged
    assert "Maria" not in logged and "ferritin" not in logged
