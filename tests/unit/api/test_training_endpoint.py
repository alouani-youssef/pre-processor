import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.inference.store import ModelRef, ModelStore, refresh_use_case
from app.server import create_app
from app.use_cases.loader import load_use_case
from settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]
UC = "reservation_management"


class FakeEngine:
    def __init__(self, ref: ModelRef) -> None:
        self.use_case = ref.use_case
        self.version = ref.version


@pytest.fixture
def setup(
    make_training_jobs: Any, monkeypatch: pytest.MonkeyPatch
) -> tuple[TestClient, Settings]:
    app = create_app()
    store = ModelStore(FakeEngine, max_loaded=4)  # type: ignore[arg-type]
    store.set_use_case(UC, {}, None)
    app.state.model_store = store
    use_case = load_use_case(REPO_ROOT / "uses_cases" / UC / "def.yaml")
    jobs = make_training_jobs(
        on_trained=lambda _: refresh_use_case(store, jobs.settings, use_case)
    )
    app.state.training_jobs = jobs
    monkeypatch.setattr("app.api.training.get_settings", lambda: jobs.settings)
    return TestClient(app), jobs.settings


def test_training_is_accepted_then_status_and_metrics(
    setup: tuple[TestClient, Settings],
) -> None:
    client, _ = setup
    accepted = client.post(
        "/v1/training", json={"use_case": UC, "language": "en", "version": "v1"}
    )
    assert accepted.status_code == 202
    assert accepted.json() == {
        "accepted": True,
        "model": f"{UC}:v1",
        "status": "queued",
        "reused": False,
        "status_url": f"/v1/training/{UC}:v1",
    }

    status = client.get(f"/v1/training/{UC}:v1")
    assert status.status_code == 200
    body = status.json()
    assert body["status"] == "succeeded"
    assert body["evaluation"]["status"] == "succeeded"

    # served without restart, and its metrics are readable by reference or `latest`
    assert client.get("/v1/models").json()["models"][0]["model"] == f"{UC}:v1"
    for ref in (f"{UC}:v1", f"{UC}:latest", UC):
        metrics = client.get("/v1/metrics", params={"model": ref})
        assert metrics.status_code == 200
        data = metrics.json()
        assert data["model"] == f"{UC}:v1"
        assert data["evaluation"]["languages"] == {"en": {"ok": True}}
        assert data["evaluated_at"]
        assert data["training"]["classifiers"] == {"en": {"intent": 1}}

    again = client.post("/v1/training", json={"use_case": UC, "language": "en"})
    assert again.status_code == 202
    assert again.json()["reused"] is True and again.json()["model"] == f"{UC}:v1"


def test_training_errors(setup: tuple[TestClient, Settings]) -> None:
    client, _ = setup
    assert client.post("/v1/training", json={"use_case": "nope"}).status_code == 404
    assert (
        client.post("/v1/training", json={"use_case": UC, "version": "latest"}).status_code
        == 422
    )
    assert client.get(f"/v1/training/{UC}:missing").status_code == 404
    assert client.get(f"/v1/training/{UC}").status_code == 422
    assert client.get("/v1/training/bad:ref:x").status_code == 422


def test_metrics_unknown_model(setup: tuple[TestClient, Settings]) -> None:
    client, _ = setup
    def get(model: str) -> int:
        return client.get("/v1/metrics", params={"model": model}).status_code

    assert get(f"{UC}:nope") == 404
    assert get(UC) == 404  # nothing trained yet
    assert get("unknown") == 404
    assert get("bad:ref:x") == 422
    assert client.get("/v1/metrics").status_code == 422  # `model` is required


def test_openapi_documents_metrics_query_and_errors(setup: tuple[TestClient, Settings]) -> None:
    client, _ = setup
    spec = client.get("/openapi.json").json()
    assert "/v1/models/{model}/metrics" not in spec["paths"]
    op = spec["paths"]["/v1/metrics"]["get"]
    assert op["tags"] == ["models"]
    assert [(p["name"], p["in"], p["required"]) for p in op["parameters"]] == [
        ("model", "query", True)
    ]
    assert {"200", "404", "422", "503"} <= set(op["responses"])
    assert spec["paths"]["/v1/parse"]["post"]["tags"] == ["inference"]
    evaluate = spec["paths"]["/v1/evaluate"]["post"]
    assert "requestBody" not in evaluate
    assert [p["name"] for p in evaluate["parameters"]] == ["model"]  # always calibrates
    assert {"202", "404"} <= set(evaluate["responses"])  # queued, like training
    assert {t["name"] for t in spec["tags"]} >= {"language", "inference", "models", "training"}


def test_list_use_cases(setup: tuple[TestClient, Settings]) -> None:
    client, settings = setup
    response = client.get("/v1/use-cases")
    assert response.status_code == 200
    entry = next(e for e in response.json()["use_cases"] if e["name"] == UC)
    definition = load_use_case(REPO_ROOT / "uses_cases" / UC / "def.yaml")
    assert entry["valid"] is True
    assert entry["ontology_version"] == definition.version
    assert entry["languages"] == list(definition.languages)
    assert entry["datasets"]["en"] == {"train": True, "eval": True}
    assert "en" in entry["trainable_languages"]
    assert entry["models"] == []

    client.post("/v1/training", json={"use_case": UC, "language": "en", "version": "v1"})
    entry = next(e for e in client.get("/v1/use-cases").json()["use_cases"] if e["name"] == UC)
    assert entry["models"] == [f"{UC}:v1"]
    assert json.loads(
        (settings.artifacts_dir / ".jobs" / UC / "v1.json").read_text(encoding="utf-8")
    )["status"] == "succeeded"


@pytest.fixture
def doc_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Settings]:
    """A temp use-cases folder holding only the synthetic document use case."""
    from conftest import InlineExecutor, fake_evaluate, fake_train
    from doc_fixtures import write_use_case

    from app.training.jobs import TrainingJobs

    write_use_case(tmp_path / "uses_cases")
    settings = Settings(
        use_cases_dir=tmp_path / "uses_cases",
        artifacts_dir=tmp_path / "artifacts",
        packages_dir=tmp_path / "packages",
    )
    app = create_app()
    app.state.model_store = ModelStore(FakeEngine, max_loaded=4)  # type: ignore[arg-type]
    app.state.training_jobs = TrainingJobs(
        settings,
        executor=InlineExecutor(),
        evaluation_executor=InlineExecutor(),
        train=fake_train,
        evaluate=fake_evaluate,
    )
    monkeypatch.setattr("app.api.training.get_settings", lambda: settings)
    return TestClient(app), settings


def test_document_use_case_trains(doc_setup: tuple[TestClient, Settings]) -> None:
    client, settings = doc_setup
    response = client.post("/v1/training", json={"use_case": "doc_case", "version": "v1"})
    assert response.status_code == 202
    record = json.loads(
        (settings.artifacts_dir / ".jobs" / "doc_case" / "v1.json").read_text(encoding="utf-8")
    )
    assert record["status"] == "succeeded"


def test_document_use_case_listed_trainable(doc_setup: tuple[TestClient, Settings]) -> None:
    client, _ = doc_setup
    entries = {e["name"]: e for e in client.get("/v1/use-cases").json()["use_cases"]}
    assert entries["doc_case"]["valid"] is True
    assert entries["doc_case"]["trainable_languages"] == ["en"]
