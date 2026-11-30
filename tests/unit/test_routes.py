from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.readiness import DependencyStatus, ReadinessReport, get_readiness_service
from app.server import create_app
from settings import get_settings


class FakeReadiness:
    def __init__(self, report: ReadinessReport) -> None:
        self.report = report

    def check(self) -> ReadinessReport:
        return self.report


def client_with(report: ReadinessReport) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_readiness_service] = lambda: FakeReadiness(report)
    return TestClient(app)


OK = DependencyStatus(ok=True)


def test_health_ok() -> None:
    response = TestClient(create_app()).get("/health")
    assert response.status_code == 200 and response.json() == {"status": "ok"}


def test_ready_returns_200_when_all_ok() -> None:
    report = ReadinessReport(status="ready", dependencies={"database": OK, "duckling": OK})
    response = client_with(report).get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_ready_returns_503_when_duckling_down() -> None:
    down = DependencyStatus(ok=False, detail="ConnectError")
    report = ReadinessReport(status="not_ready", dependencies={"database": OK, "duckling": down})
    response = client_with(report).get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["dependencies"]["duckling"]["ok"] is False


def test_missing_language_model_makes_app_not_ready_but_up(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FASTTEXT_MODEL_PATH", str(tmp_path / "missing.ftz"))
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            assert client.get("/health").status_code == 200
            detect = client.post("/v1/detect", json={"text": "Book a table"})
            assert detect.status_code == 503
            ready = client.get("/ready")
    finally:
        get_settings.cache_clear()
    assert ready.status_code == 503
    model = ready.json()["dependencies"]["fasttext_model"]
    assert model == {"ok": False, "detail": "FileNotFoundError"}
