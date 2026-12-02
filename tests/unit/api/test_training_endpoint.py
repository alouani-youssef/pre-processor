import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.inference.store import ModelRef, ModelStore, refresh_use_case
from app.server import create_app
from app.training.jobs import TrainingJobs
from app.use_cases.loader import load_use_case
from settings import Settings

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "training"))
from test_jobs import InlineExecutor, fake_evaluate, fake_train  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
UC = "reservation_management"


class FakeEngine:
    def __init__(self, ref: ModelRef) -> None:
        self.use_case = ref.use_case
        self.version = ref.version


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Settings]:
    settings = Settings(
        use_cases_dir=REPO_ROOT / "uses_cases",
        artifacts_dir=tmp_path / "artifacts",
        packages_dir=tmp_path / "packages",
    )
    monkeypatch.setattr("app.api.training.get_settings", lambda: settings)
    app = create_app()
    store = ModelStore(FakeEngine, max_loaded=4)  # type: ignore[arg-type]
    store.set_use_case(UC, {}, None)
    app.state.model_store = store
    use_case = load_use_case(REPO_ROOT / "uses_cases" / UC / "def.yaml")
    app.state.training_jobs = TrainingJobs(
        settings,
        executor=InlineExecutor(),
        train=fake_train,
        evaluate=fake_evaluate,
        on_trained=lambda _: refresh_use_case(store, settings, use_case),
    )
    return TestClient(app), settings


def test_training_is_accepted_then_status_and_metrics(
    setup: tuple[TestClient, Settings],
) -> None:
    client, _ = setup
    accepted = client.post("/v1/training", json={"use_case": UC, "language": "en", "version": "v1"})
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
        metrics = client.get(f"/v1/models/{ref}/metrics")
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
    assert client.get(f"/v1/models/{UC}:nope/metrics").status_code == 404
    assert client.get(f"/v1/models/{UC}/metrics").status_code == 404  # nothing trained yet
    assert client.get("/v1/models/unknown/metrics").status_code == 404


def test_list_use_cases(setup: tuple[TestClient, Settings], tmp_path: Path) -> None:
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
