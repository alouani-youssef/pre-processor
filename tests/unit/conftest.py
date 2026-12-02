"""Shared fakes for training-job tests (no real model training or Duckling)."""

import json
from collections.abc import Callable
from concurrent.futures import Executor, Future
from pathlib import Path
from typing import Any

import pytest

from app.artifacts import artifact_version_dir
from app.core.contracts import UseCase
from app.training.jobs import TrainingJobs
from app.training.service import TrainingPlan
from settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]


class InlineExecutor(Executor):
    """Runs jobs immediately, so a test sees the finished state after `submit`."""

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        future: Future[Any] = Future()
        future.set_result(fn(*args, **kwargs))
        return future


class ParkedExecutor(Executor):
    """Never runs jobs: they stay `queued`, like work waiting behind a busy worker."""

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        return Future()


def fake_train(settings: Settings, plan: TrainingPlan) -> None:
    version_dir = artifact_version_dir(settings.artifacts_dir, plan.use_case.name, plan.version)
    for lang in plan.languages:
        (version_dir / "classifiers" / lang).mkdir(parents=True)
        (version_dir / "classifiers" / lang / "intent.joblib").write_bytes(b"")
        (version_dir / "classifiers" / lang / "metrics.json").write_text('{"intent": 1}')
        (version_dir / "slots" / lang / "model").mkdir(parents=True)
    (version_dir / "training.json").write_text(
        json.dumps(
            {
                "languages": plan.languages,
                "training_fingerprint": plan.fingerprint,
                "created_at": "2026-12-02T10:00:00+00:00",
            }
        )
    )


def fake_evaluate(
    settings: Settings, use_case: UseCase, version: str, languages: list[str]
) -> dict[str, Any]:
    return {"use_case": use_case.name, "languages": {lang: {"ok": True} for lang in languages}}


TrainingJobsFactory = Callable[..., TrainingJobs]


@pytest.fixture
def make_training_jobs(tmp_path: Path) -> TrainingJobsFactory:
    """Build `TrainingJobs` on the real use cases, a temp artifacts dir and fake training."""

    def factory(**kwargs: Any) -> TrainingJobs:
        settings = Settings(
            use_cases_dir=REPO_ROOT / "uses_cases",
            artifacts_dir=tmp_path / "artifacts",
            packages_dir=tmp_path / "packages",
        )
        options: dict[str, Any] = {
            "executor": InlineExecutor(),
            "evaluation_executor": InlineExecutor(),
            "train": fake_train,
            "evaluate": fake_evaluate,
        }
        options.update(kwargs)
        return TrainingJobs(settings, **options)

    return factory
