"""Validation of the recording endpoint."""
import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def started(monkeypatch):
    labels = []
    monkeypatch.setattr(main.bridge, "start_local_recording",
                        lambda label: labels.append(label) or f"{label}.jsonl")
    return labels


@pytest.mark.parametrize("body", ["", "not json", "[]", "{}", '{"id": "dancing"}', '{"id": ["empty"]}'])
def test_bad_requests_get_a_400_and_record_nothing(started, body):
    r = TestClient(main.app).post("/api/v1/recording/start", content=body)
    assert r.status_code == 400
    assert r.json()["error"]
    assert started == []


def test_known_label_starts_recording(started):
    r = TestClient(main.app).post("/api/v1/recording/start", json={"id": "still"})
    assert r.status_code == 200
    assert r.json() == {"message": "Recording still", "file": "still.jsonl"}
    assert started == ["still"]
