from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import training as training_api
from app.inference.store import ModelStore
from app.readiness import DependencyStatus
from app.server import create_app
from app.training.service import TrainingResult

REPO_ROOT = Path(__file__).resolve().parents[3]


class FakeEngine:
    version = "v1"


def test_training_reloads_served_model_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        training_api, "run_training", lambda **_: TrainingResult("v1", True, "abc")
    )
    reloaded = ModelStore()
    reloaded.register(FakeEngine(), activate=True)  # type: ignore[arg-type]
    monkeypatch.setattr(
        training_api,
        "load_model_store",
        lambda *a, **k: (reloaded, {"inference": DependencyStatus(ok=True)}),
    )
    settings = training_api.get_settings()
    monkeypatch.setattr(settings, "use_cases_dir", REPO_ROOT / "uses_cases")
    monkeypatch.setattr(settings, "use_case_path", REPO_ROOT / "uses_cases/reservation_management/def.yaml")

    app = create_app()
    app.state.model_store = ModelStore()  # empty: inference unavailable before training
    response = TestClient(app).post("/v1/training", json={"use_case": "reservation"})

    assert response.status_code == 200
    assert app.state.model_store is reloaded
    assert app.state.model_store.versions() == ["v1"]


def test_training_other_use_case_does_not_touch_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        training_api, "run_training", lambda **_: TrainingResult("v1", True, "abc")
    )

    def fail(*a, **k):  # type: ignore[no-untyped-def]
        raise AssertionError("store must not reload for a use case that is not served")

    monkeypatch.setattr(training_api, "load_model_store", fail)
    settings = training_api.get_settings()
    monkeypatch.setattr(settings, "use_cases_dir", REPO_ROOT / "uses_cases")
    monkeypatch.setattr(settings, "use_case_path", REPO_ROOT / "uses_cases/reservation_management/def.yaml")

    app = create_app()
    original = ModelStore()
    app.state.model_store = original
    response = TestClient(app).post("/v1/training", json={"use_case": "complaint"})

    assert response.status_code == 200
    assert app.state.model_store is original
