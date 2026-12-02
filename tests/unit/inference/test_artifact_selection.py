import json
from pathlib import Path

import pytest

from app.artifacts import best_servable_artifact_version, servable_languages
from app.inference import store as store_module
from app.inference.store import load_model_store
from settings import Settings

USE_CASE = "reservation_management"
REPO_ROOT = Path(__file__).resolve().parents[3]


def make_version(
    artifacts: Path, version: str, languages: list[str], created_at: str
) -> Path:
    version_dir = artifacts / USE_CASE / version
    for lang in languages:
        (version_dir / "classifiers" / lang).mkdir(parents=True)
        (version_dir / "classifiers" / lang / "intent.joblib").write_bytes(b"")
        (version_dir / "slots" / lang / "model").mkdir(parents=True)
    (version_dir / "training.json").write_text(
        json.dumps({"languages": languages, "created_at": created_at}), encoding="utf-8"
    )
    return version_dir


def test_partial_language_version_is_servable(tmp_path: Path) -> None:
    version_dir = make_version(tmp_path, "v1", ["en"], "2026-12-02T10:00:00+00:00")
    assert servable_languages(version_dir, ["en", "fr"]) == ["en"]
    assert best_servable_artifact_version(tmp_path, USE_CASE, ["en", "fr"]) == ("v1", ["en"])


def test_full_coverage_preferred_over_newer_partial(tmp_path: Path) -> None:
    make_version(tmp_path, "full", ["en", "fr"], "2026-12-01T10:00:00+00:00")
    make_version(tmp_path, "partial", ["en"], "2026-12-02T10:00:00+00:00")
    assert best_servable_artifact_version(tmp_path, USE_CASE, ["en", "fr"]) == (
        "full",
        ["en", "fr"],
    )


def test_no_servable_version(tmp_path: Path) -> None:
    (tmp_path / USE_CASE / "empty").mkdir(parents=True)
    assert best_servable_artifact_version(tmp_path, USE_CASE, ["en", "fr"]) is None


def test_store_loads_partial_language_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_version(tmp_path, "v1", ["en"], "2026-12-02T10:00:00+00:00")
    captured: dict[str, object] = {}

    class FakeEngine:
        version = "v1"

    def fake_from_artifacts(use_case, artifacts_dir, **kwargs):  # type: ignore[no-untyped-def]
        captured.update(kwargs)
        return FakeEngine()

    monkeypatch.setattr(
        store_module.InferenceEngine, "from_artifacts", staticmethod(fake_from_artifacts)
    )
    settings = Settings(
        use_case_path=REPO_ROOT / "uses_cases/reservation_management/def.yaml",
        artifacts_dir=tmp_path,
        packages_dir=tmp_path / "no-packages",
        model_version=None,
    )
    store, statuses = load_model_store(settings, client=None)  # type: ignore[arg-type]
    assert statuses["inference"].ok
    assert store.versions() == ["v1"]
    assert captured["languages"] == ["en"]
