"""`POST /v1/evaluate` queues the version's evaluation; the report is saved for `/v1/metrics`."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.artifacts import read_model_metrics
from app.inference.store import ModelStore
from app.server import create_app
from app.training.jobs import TrainingJobs

UC = "reservation_management"


@pytest.fixture
def jobs(make_training_jobs: Any) -> TrainingJobs:
    return make_training_jobs()  # type: ignore[no-any-return]


@pytest.fixture
def http(jobs: TrainingJobs, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr("app.api.v1.get_settings", lambda: jobs.settings)
    app = create_app()
    store = ModelStore(lambda ref: ref, max_loaded=1)  # type: ignore[arg-type,return-value]
    store.set_use_case(UC, {}, None)
    app.state.model_store = store
    app.state.training_jobs = jobs
    return TestClient(app)


def _report(jobs: TrainingJobs, version: str) -> Path:
    return jobs.settings.artifacts_dir / UC / version / "evaluation.json"


def test_evaluate_queues_and_saves_the_report(http: TestClient, jobs: TrainingJobs) -> None:
    jobs.submit(UC, "v1", "en")
    _report(jobs, "v1").unlink()  # as if its evaluation had failed

    response = http.post("/v1/evaluate", params={"model": f"{UC}:v1"})

    assert response.status_code == 202
    body = response.json()
    assert body["model"] == f"{UC}:v1"
    assert body["evaluation"]["status"] == "pending"  # queued; ran inline in this test
    assert _report(jobs, "v1").is_file()
    metrics = read_model_metrics(_report(jobs, "v1").parent)  # what GET /v1/metrics serves
    assert metrics["evaluation"] is not None
    assert metrics["evaluated_at"] is not None


def test_evaluate_latest_without_trained_model_is_404(http: TestClient) -> None:
    for ref in (UC, f"{UC}:latest"):
        response = http.post("/v1/evaluate", params={"model": ref})
        assert response.status_code == 404
        assert response.json()["detail"] == f"no trained model for use case: {UC}"


def test_evaluate_errors(http: TestClient) -> None:
    assert http.post("/v1/evaluate").status_code == 422  # `model` is required
    assert http.post("/v1/evaluate", params={"model": "bad:ref:x"}).status_code == 422
    assert http.post("/v1/evaluate", params={"model": "unknown:v1"}).status_code == 404
    missing = http.post("/v1/evaluate", params={"model": f"{UC}:gone"})
    assert missing.status_code == 404
    assert missing.json()["detail"] == f"unknown model: {UC}:gone (not trained)"
