from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import training as training_api
from app.inference.store import ModelRef, ModelStore
from app.server import create_app
from app.training.service import TrainingResult

REPO_ROOT = Path(__file__).resolve().parents[3]


class FakeEngine:
    def __init__(self, ref: ModelRef) -> None:
        self.use_case = ref.use_case
        self.version = ref.version


def test_training_refreshes_only_the_trained_use_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        training_api, "run_training", lambda **_: TrainingResult("v1", True, "abc")
    )
    artifacts = tmp_path / "artifacts"
    version_dir = artifacts / "reservation_management" / "v1"
    (version_dir / "classifiers" / "en").mkdir(parents=True)
    (version_dir / "classifiers" / "en" / "intent.joblib").write_bytes(b"")
    (version_dir / "slots" / "en" / "model").mkdir(parents=True)
    (version_dir / "training.json").write_text('{"languages": ["en"]}', encoding="utf-8")

    settings = training_api.get_settings()
    monkeypatch.setattr(settings, "use_cases_dir", REPO_ROOT / "uses_cases")
    monkeypatch.setattr(settings, "artifacts_dir", artifacts)
    monkeypatch.setattr(settings, "packages_dir", tmp_path / "packages")

    app = create_app()
    store = ModelStore(FakeEngine, max_loaded=4)  # type: ignore[arg-type]
    store.set_use_case("complaint", {}, None)
    app.state.model_store = store

    response = TestClient(app).post(
        "/v1/training", json={"use_case": "reservation_management"}
    )

    assert response.status_code == 200
    assert store.active_version("reservation_management") == "v1"
    assert store.loaded("reservation_management") == ["v1"]
    assert store.active_version("complaint") is None


def test_training_unknown_use_case_is_404() -> None:
    response = TestClient(create_app()).post("/v1/training", json={"use_case": "nope"})
    assert response.status_code == 404
