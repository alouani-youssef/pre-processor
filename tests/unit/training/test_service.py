import json
from pathlib import Path
from typing import Any

import pytest
from doc_fixtures import write_use_case

from app.artifacts import artifact_version_dir, servable_languages
from app.training import service
from app.training.service import TrainingPlan, execute_training
from app.use_cases.loader import load_use_case
from settings import Settings


def _plan(tmp_path: Path) -> tuple[Settings, TrainingPlan]:
    path = write_use_case(tmp_path / "uses_cases")
    settings = Settings(
        use_cases_dir=tmp_path / "uses_cases",
        artifacts_dir=tmp_path / "artifacts",
        encoders={"en": tmp_path / "enc"},
    )
    plan = TrainingPlan(
        use_case=load_use_case(path),
        use_case_path=path,
        languages=["en"],
        language="en",
        version="v1",
        fingerprint="f",
        input_checksums={},
        reused=False,
    )
    return settings, plan


def test_execute_training_document_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, plan = _plan(tmp_path)
    calls: dict[str, list[str]] = {}

    def fake_documents(argv: list[str]) -> int:
        calls["documents"] = argv
        out = Path(argv[argv.index("--out") + 1])
        labels = artifact_version_dir(out, "doc_case", "v1") / "classifiers" / "en" / "labels"
        labels.mkdir(parents=True)
        return 0

    def forbidden(argv: list[str]) -> int:
        raise AssertionError("message trainers must not run for a document use case")

    monkeypatch.setattr(service, "train_documents", fake_documents)
    monkeypatch.setattr(service, "train_classifiers", forbidden)
    monkeypatch.setattr(service, "train_slots", forbidden)
    execute_training(settings, plan)

    argv = calls["documents"]
    assert json.loads(argv[argv.index("--encoders") + 1]) == {"en": str(tmp_path / "enc")}
    version_dir = artifact_version_dir(settings.artifacts_dir, "doc_case", "v1")
    manifest: dict[str, Any] = json.loads((version_dir / "training.json").read_text())
    assert manifest["kind"] == "document"
    assert servable_languages(version_dir, ["en", "fr"]) == ["en"]


def test_servable_languages_message_rule_unchanged(tmp_path: Path) -> None:
    version_dir = tmp_path / "v1"
    (version_dir / "classifiers" / "en" / "labels").mkdir(parents=True)
    (version_dir / "training.json").write_text(json.dumps({"languages": ["en"]}))
    assert servable_languages(version_dir, ["en"]) == []
    (version_dir / "classifiers" / "en" / "intent.joblib").write_bytes(b"")
    (version_dir / "slots" / "en" / "model").mkdir(parents=True)
    assert servable_languages(version_dir, ["en"]) == ["en"]
