from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.server import create_app
from settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    settings = Settings(
        use_cases_dir=REPO_ROOT / "uses_cases", artifacts_dir=REPO_ROOT / "artifacts"
    )
    monkeypatch.setattr("app.api.studio.get_settings", lambda: settings)
    return TestClient(create_app())


def test_use_case_detail(client: TestClient) -> None:
    r = client.get("/v1/use-cases/reservation_management")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "reservation_management"
    assert body["ontology_version"] == 4
    assert len(body["revision"]) == 64
    assert {i["name"] for i in body["ontology"]["intents"]} >= {
        "reservation.create",
        "reservation.cancel",
    }
    assert "reservation.create" in body["ontology"]["slots"]
    assert body["datasets"]["en"] == {"train": True, "eval": True}
    assert "ar" not in body["datasets"]


def test_use_case_detail_unknown_is_404(client: TestClient) -> None:
    assert client.get("/v1/use-cases/nope").status_code == 404


def test_invalid_use_case_reports_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "def.yaml").write_text("name: broken\nversion: x\n")
    settings = Settings(use_cases_dir=tmp_path, artifacts_dir=tmp_path / "artifacts")
    monkeypatch.setattr("app.api.studio.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.training.get_settings", lambda: settings)
    client = TestClient(create_app())

    entries = {e["name"]: e for e in client.get("/v1/use-cases").json()["use_cases"]}
    broken = entries["broken"]
    assert broken["valid"] is False
    assert isinstance(broken["error"], str) and broken["error"]
    assert broken["error_message"]

    assert client.get("/v1/use-cases/broken").status_code == 422
