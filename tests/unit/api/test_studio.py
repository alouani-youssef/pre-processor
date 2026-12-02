import shutil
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


def _tmp_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_case: str) -> TestClient:
    shutil.copy2(REPO_ROOT / "uses_cases" / use_case / "def.yaml", _mkdir(tmp_path / use_case))
    settings = Settings(use_cases_dir=tmp_path, artifacts_dir=tmp_path / "artifacts")
    monkeypatch.setattr("app.api.studio.get_settings", lambda: settings)
    return TestClient(create_app())


def _mkdir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_train(tmp_path: Path, use_case: str, content: str) -> None:
    folder = _mkdir(tmp_path / use_case / "en")
    (folder / "train.yaml").write_text(content)


def test_dataset_train_en(client: TestClient) -> None:
    r = client.get("/v1/use-cases/reservation_management/datasets/en/train")
    assert r.status_code == 200
    b = r.json()
    assert b["split"] == "train" and b["language"] == "en" and len(b["revision"]) == 64
    assert "examples" not in b["header"] and b["header"]["language"] == "en"
    res001 = next(e for e in b["examples"] if e["id"] == "RES001")
    assert res001["intent"] == "reservation.create"
    span = next(s for s in res001["spans"] if s["type"] == "customer_name")
    assert (span["start"], span["end"], span["value"], span["invalid"]) == (
        79,
        89,
        "John Smith",
        False,
    )
    assert all("start" not in label for e in b["examples"] for label in e["labels"])
    assert any(e["labels"] for e in b["examples"])
    assert not [i for i in b["issues"] if i["severity"] == "error"]


def test_dataset_undeclared_language_404(client: TestClient) -> None:
    assert client.get("/v1/use-cases/reservation_management/datasets/ar/train").status_code == 404


def test_dataset_bad_split_422(client: TestClient) -> None:
    assert client.get("/v1/use-cases/reservation_management/datasets/en/test").status_code == 422


def test_dataset_missing_file_404(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _tmp_client(tmp_path, monkeypatch, "complaint_management")
    r = client.get("/v1/use-cases/complaint_management/datasets/en/train")
    assert r.status_code == 404


def test_dataset_serves_examples_with_issues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _tmp_client(tmp_path, monkeypatch, "complaint_management")
    _write_train(
        tmp_path,
        "complaint_management",
        """dataset:
  name: t
  language: en
  examples:
  - id: A
    intent: complaint.submit
    text: The soup was cold
    entities:
    - type: feedback
      value: The soup was cold
      start: 0
      end: 17
  - id: B
    intent: nope
    text: The soup was cold
    entities:
    - type: feedback
      value: soup
      start: 0
      end: 17
""",
    )
    r = client.get("/v1/use-cases/complaint_management/datasets/en/train")
    assert r.status_code == 200
    b = r.json()
    assert [e["id"] for e in b["examples"]] == ["A", "B"]
    assert b["examples"][0]["spans"][0]["invalid"] is False
    assert b["examples"][1]["spans"][0]["invalid"] is True
    assert any(i["severity"] == "error" and i["example_id"] == "B" for i in b["issues"])


def test_dataset_unparseable_yaml_422(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _tmp_client(tmp_path, monkeypatch, "complaint_management")
    _write_train(tmp_path, "complaint_management", "dataset: [unclosed")
    r = client.get("/v1/use-cases/complaint_management/datasets/en/train")
    assert r.status_code == 422
