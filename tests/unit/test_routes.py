from fastapi.testclient import TestClient

from app.readiness import DependencyStatus, ReadinessReport, get_readiness_service
from app.server import create_app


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
