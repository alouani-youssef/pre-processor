from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.inference.store import ModelStore
from app.server import create_app
from settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]
UC = "reservation_management"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, list[Any]]:
    settings = Settings(use_cases_dir=REPO_ROOT / "uses_cases", artifacts_dir=tmp_path)
    monkeypatch.setattr("app.api.v1.get_settings", lambda: settings)
    calls: list[Any] = []

    def fake_evaluate_all(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        if kwargs["version"] == "gone":
            raise FileNotFoundError(2, "missing", "artifacts/x")
        return {"version": kwargs["version"]}

    monkeypatch.setattr("app.api.v1.evaluate_all", fake_evaluate_all)
    monkeypatch.setattr("app.api.v1.default_extractor", lambda *a: None)
    app = create_app()
    store = ModelStore(lambda ref: ref, max_loaded=1)  # type: ignore[arg-type,return-value]
    store.set_use_case(UC, {}, None)
    app.state.model_store = store
    return TestClient(app), calls


def test_evaluate_pinned_version(client: tuple[TestClient, list[Any]]) -> None:
    http, calls = client
    response = http.post("/v1/evaluate", params={"model": f"{UC}:v1", "calibrate": "false"})
    assert response.status_code == 200
    assert response.json() == {"version": "v1"}
    assert calls[0]["calibrate"] is False
    assert calls[0]["use_case"].name == UC


def test_evaluate_latest_without_trained_model_is_404(
    client: tuple[TestClient, list[Any]],
) -> None:
    http, calls = client
    for ref in (UC, f"{UC}:latest"):
        response = http.post("/v1/evaluate", params={"model": ref})
        assert response.status_code == 404
        assert response.json()["detail"] == f"no trained model for use case: {UC}"
    assert calls == []


def test_evaluate_errors(client: tuple[TestClient, list[Any]]) -> None:
    http, _ = client
    assert http.post("/v1/evaluate").status_code == 422  # `model` is required
    assert http.post("/v1/evaluate", params={"model": "bad:ref:x"}).status_code == 422
    assert http.post("/v1/evaluate", params={"model": "unknown:v1"}).status_code == 404
    missing = http.post("/v1/evaluate", params={"model": f"{UC}:gone"})
    assert missing.status_code == 404
    assert missing.json()["detail"].startswith(f"unknown model: {UC}:gone")
