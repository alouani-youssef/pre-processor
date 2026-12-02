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


def test_invalid_use_case_reports_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert b["limit"] == 50 and b["offset"] == 0 and len(b["examples"]) == 50
    assert b["total"] == b["total_all"] and b["total_all"] > 50
    assert "issues" not in b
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
    assert b["issue_totals"]["error"] == 0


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
    assert any(i["severity"] == "error" for i in b["examples"][1]["issues"])
    assert b["issue_totals"]["error"] >= 1
    assert b["facets"]["issues"]["error"] == 1


def test_dataset_filters_via_query(client: TestClient) -> None:
    r = client.get(
        "/v1/use-cases/reservation_management/datasets/en/train",
        params={"intent": "reservation.create", "limit": 5},
    )
    assert r.status_code == 200
    b = r.json()
    assert b["limit"] == 5 and len(b["examples"]) == 5
    assert b["total"] == b["facets"]["intents"]["reservation.create"]
    assert b["total"] < b["total_all"]
    assert all(e["intent"] == "reservation.create" for e in b["examples"])
    assert len(b["facets"]["intents"]) > 1  # own dimension not applied


def test_dataset_limit_bounds(client: TestClient) -> None:
    url = "/v1/use-cases/reservation_management/datasets/en/train"
    assert client.get(url, params={"limit": 201}).status_code == 422
    assert client.get(url, params={"limit": 0}).status_code == 422
    assert client.get(url, params={"offset": -1}).status_code == 422
    assert client.get(url, params={"issues": "bogus"}).status_code == 422
    past = client.get(url, params={"offset": 100000}).json()
    assert past["examples"] == [] and past["total"] == past["total_all"]


def test_dataset_file_issues_on_every_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _tmp_client(tmp_path, monkeypatch, "complaint_management")
    rows = "".join(
        f"  - id: E{i}\n    intent: complaint.submit\n    text: cold soup {i}\n" for i in range(60)
    )
    _write_train(tmp_path, "complaint_management", f"dataset:\n  name: t\n  examples:\n{rows}")
    url = "/v1/use-cases/complaint_management/datasets/en/train"
    for offset in (0, 50):
        b = client.get(url, params={"offset": offset}).json()
        assert any(i["example_id"] is None for i in b["file_issues"])


def test_dataset_unparseable_yaml_422(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _tmp_client(tmp_path, monkeypatch, "complaint_management")
    _write_train(tmp_path, "complaint_management", "dataset: [unclosed")
    r = client.get("/v1/use-cases/complaint_management/datasets/en/train")
    assert r.status_code == 422


def _settings_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    settings = Settings(use_cases_dir=REPO_ROOT / "uses_cases", artifacts_dir=tmp_path)
    monkeypatch.setattr("app.api.studio.get_settings", lambda: settings)
    return TestClient(create_app())


def test_versions_real_artifacts_no_store(client: TestClient) -> None:
    r = client.get("/v1/use-cases/complaint_management/versions")
    assert r.status_code == 200
    vs = r.json()["versions"]
    assert [v["version"] for v in vs] == ["v1.1.0", "v1.0.0"]
    assert vs[0]["status"] == "succeeded" and vs[0]["evaluation"]["status"] == "succeeded"
    assert vs[0]["has_training_record"] and vs[0]["has_evaluation"] and vs[0]["active"] is None


def test_versions_sorted_numerically(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for v in ("v1.9.0", "v1.10.0", ".hidden"):
        (tmp_path / "complaint_management" / v).mkdir(parents=True)
    client = _settings_for(tmp_path, monkeypatch)
    vs = client.get("/v1/use-cases/complaint_management/versions").json()["versions"]
    assert [v["version"] for v in vs] == ["v1.10.0", "v1.9.0"]


def test_versions_include_failed_job_without_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs = tmp_path / ".jobs" / "complaint_management"
    jobs.mkdir(parents=True)
    (jobs / "v2.json").write_text(
        '{"use_case": "complaint_management", "version": "v2", "status": "failed",'
        ' "error": "boom", "submitted_at": "2026-01-01T00:00:00+00:00"}'
    )
    client = _settings_for(tmp_path, monkeypatch)
    (v,) = client.get("/v1/use-cases/complaint_management/versions").json()["versions"]
    assert v["status"] == "failed" and v["error"] == "boom"
    assert v["has_artifacts"] is False and v["has_evaluation"] is False
    assert v["has_training_record"] is False


def test_training_record(client: TestClient) -> None:
    r = client.get("/v1/models/reservation_management:v1.0.0/training")
    assert r.status_code == 200 and r.json()["ontology_version"] == 4
    assert client.get("/v1/models/reservation_management:v9.9.9/training").status_code == 404
    assert client.get("/v1/models/reservation_management/training").status_code == 404


def test_dataset_non_utf8_422(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _tmp_client(tmp_path, monkeypatch, "complaint_management")
    folder = _mkdir(tmp_path / "complaint_management" / "en")
    (folder / "train.yaml").write_bytes(b"dataset:\n  name: \xff\xfe\n")
    r = client.get("/v1/use-cases/complaint_management/datasets/en/train")
    assert r.status_code == 422


def test_dataset_null_fields_are_empty_strings(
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
  - id:
    intent: complaint.submit
    text:
    entities:
    - type: feedback
      value:
      start: 0
      end: 1
""",
    )
    r = client.get("/v1/use-cases/complaint_management/datasets/en/train")
    assert r.status_code == 200
    (ex,) = r.json()["examples"]
    assert ex["id"] == "" and ex["text"] == ""
    assert ex["spans"][0]["value"] == ""


def test_versions_survive_malformed_job_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs = tmp_path / ".jobs" / "complaint_management"
    jobs.mkdir(parents=True)
    (jobs / "noversion.json").write_text('{"use_case": "complaint_management", "status": "failed"}')
    (jobs / "v2.json").write_text(
        '{"use_case": "complaint_management", "version": "v2", "status": "succeeded",'
        ' "evaluation": {"bogus": 1}}'
    )
    client = _settings_for(tmp_path, monkeypatch)
    r = client.get("/v1/use-cases/complaint_management/versions")
    assert r.status_code == 200
    (v,) = r.json()["versions"]
    assert v["version"] == "v2" and v["evaluation"] is None


class _StubStore:
    def active_version(self, name: str) -> str:
        return "v1.1.0"

    def loaded(self, name: str) -> list[str]:
        return ["v1.0.0"]

    def ref(self, name: str, version: str) -> None:
        return None

    def use_cases(self) -> list[str]:
        return ["complaint_management"]


def test_versions_with_store_reports_active_and_loaded(client: TestClient) -> None:
    client.app.state.model_store = _StubStore()  # type: ignore[attr-defined]
    vs = {
        v["version"]: v
        for v in client.get("/v1/use-cases/complaint_management/versions").json()["versions"]
    }
    assert (vs["v1.1.0"]["active"], vs["v1.1.0"]["loaded"]) == (True, False)
    assert (vs["v1.0.0"]["active"], vs["v1.0.0"]["loaded"]) == (False, True)


def test_metrics_disk_fallback_with_store(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(
        use_cases_dir=REPO_ROOT / "uses_cases", artifacts_dir=REPO_ROOT / "artifacts"
    )
    monkeypatch.setattr("app.api.v1.get_settings", lambda: settings)
    client.app.state.model_store = _StubStore()  # type: ignore[attr-defined]
    ok = client.get("/v1/metrics", params={"model": "complaint_management:v1.0.0"})
    assert ok.status_code == 200
    missing = client.get("/v1/metrics", params={"model": "complaint_management:v9.9.9"})
    assert missing.status_code == 404
