import json
from pathlib import Path
from typing import Any

import pytest
from doc_fixtures import FakeEncoder, dataset, use_case

from app.artifacts import artifact_version_dir
from app.documents import dump_document_dataset
from app.documents.training import train_language
from app.evaluation.documents import evaluate_documents
from app.inference import document
from app.inference.document import DocumentEngine

METRIC_KEYS = {"precision", "recall", "coverage", "accuracy", "macro_f1", "support"}


def _setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, same_text: bool = False
) -> tuple[DocumentEngine, dict[str, Path]]:
    uc = use_case()
    train = dataset()
    if same_text:
        train = train.model_copy(
            update={"examples": [e.model_copy(update={"text": "same"}) for e in train.examples]}
        )
    out = artifact_version_dir(tmp_path / "artifacts", uc.name, "v1") / "classifiers" / "en"
    metrics = train_language(train, dataset(12, start=100), uc, tmp_path, FakeEncoder(), out)
    (out / "metrics.json").write_text(json.dumps(metrics))
    monkeypatch.setattr(document, "SentenceEncoder", lambda path: FakeEncoder())
    engine = DocumentEngine.from_artifacts(
        uc, tmp_path / "artifacts", version="v1", languages=["en"], encoders={"en": tmp_path}
    )
    eval_path = tmp_path / "eval.yaml"
    dump_document_dataset(dataset(12, start=100, name="doc_eval"), eval_path)
    return engine, {"en": eval_path}


def test_scorecard_shape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine, paths = _setup(tmp_path, monkeypatch)
    report = evaluate_documents(use_case=engine.use_case, engine=engine, eval_paths=paths)
    assert report["kind"] == "document"
    assert (report["use_case"], report["ontology_version"]) == ("doc_case", 1)
    en = report["languages"]["en"]
    assert en["examples"] == 12
    assert set(en["labels"]["color"]) == METRIC_KEYS
    assert en["labels"]["color"]["support"] == {"red": 6, "blue": 6}
    for key in ("precision", "recall", "coverage", "accuracy", "macro_f1"):
        value = en["labels"]["color"][key]
        assert value is None or 0.0 <= value <= 1.0
    assert set(en["per_class"]["color"]) == {"red", "blue"}
    assert set(en["per_class"]["color"]["red"]) == {"precision", "recall", "support"}


def test_precision_ignores_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine, paths = _setup(tmp_path, monkeypatch, same_text=True)
    en = evaluate_documents(use_case=engine.use_case, engine=engine, eval_paths=paths)[
        "languages"
    ]["en"]
    assert en["labels"]["size"]["coverage"] == 0.0
    assert en["labels"]["size"]["precision"] is None
    assert en["labels"]["color"]["coverage"] == 0.0


def test_studio_compatible_shape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine, paths = _setup(tmp_path, monkeypatch)
    report = evaluate_documents(use_case=engine.use_case, engine=engine, eval_paths=paths)
    for lang in report["languages"].values():
        for metrics in lang["labels"].values():
            assert isinstance(metrics, dict)
            assert any(isinstance(v, int | float) for v in metrics.values())


def test_evaluate_version_document_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from doc_fixtures import write_use_case

    from app.training import jobs
    from settings import Settings

    write_use_case(tmp_path / "uses_cases")
    settings = Settings(use_cases_dir=tmp_path / "uses_cases", artifacts_dir=tmp_path / "a")
    seen: dict[str, Any] = {}

    def fake_engine(uc: Any, artifacts: Path, **kw: Any) -> str:
        seen["engine"] = kw
        return "engine"

    def fake_eval(**kw: Any) -> dict[str, Any]:
        seen["eval"] = kw
        return {"kind": "document"}

    def forbidden(**kw: Any) -> dict[str, Any]:
        raise AssertionError("message evaluation must not run for a document use case")

    monkeypatch.setattr(jobs.DocumentEngine, "from_artifacts", fake_engine)
    monkeypatch.setattr(jobs, "evaluate_documents", fake_eval)
    monkeypatch.setattr(jobs, "evaluate_all", forbidden)
    report = jobs.evaluate_version(settings, use_case(), "v1", ["en"])
    assert report == {"kind": "document"}
    assert seen["engine"]["version"] == "v1"
    assert seen["eval"]["engine"] == "engine"
    assert set(seen["eval"]["eval_paths"]) == {"en"}
