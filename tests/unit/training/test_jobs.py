import json
from concurrent.futures import Executor, Future
from pathlib import Path
from typing import Any

import pytest

from app.training.service import TrainingError, TrainingPlan
from settings import Settings

UC = "reservation_management"


class ParkedExecutor(Executor):
    """Never runs jobs: they stay `queued`, like work waiting behind a busy worker."""

    def submit(self, fn: Any, /, *args: Any, **kwargs: Any) -> Future[Any]:
        return Future()


def test_submit_trains_evaluates_and_serves(tmp_path: Path, make_training_jobs: Any) -> None:
    trained: list[str] = []
    jobs = make_training_jobs(on_trained=trained.append)

    submission = jobs.submit(UC, "v1", "en")

    assert not submission.reused
    assert submission.record["model"] == f"{UC}:v1"
    assert submission.record["status"] == "queued"
    final = jobs.status(UC, "v1")
    assert final is not None
    assert final["status"] == "succeeded"
    assert final["evaluation"] == {"status": "succeeded", "error": None}
    assert final["started_at"] and final["finished_at"]
    assert trained == [UC]
    evaluation = json.loads(
        (tmp_path / "artifacts" / UC / "v1" / "evaluation.json").read_text(encoding="utf-8")
    )
    assert evaluation["model"] == f"{UC}:v1"
    assert evaluation["report"]["languages"] == {"en": {"ok": True}}


def test_unchanged_inputs_reuse_existing_version(make_training_jobs: Any) -> None:
    jobs = make_training_jobs()
    jobs.submit(UC, "v1", "en")
    again = jobs.submit(UC, None, "en")
    assert again.reused
    assert again.record["model"] == f"{UC}:v1"
    assert again.record["status"] == "succeeded"


def test_unchanged_inputs_reuse_queued_job(make_training_jobs: Any) -> None:
    jobs = make_training_jobs(executor=ParkedExecutor())
    first = jobs.submit(UC, None, "en")
    second = jobs.submit(UC, None, "en")
    assert second.reused
    assert second.record["model"] == first.record["model"]
    assert second.record["status"] == "queued"


def test_version_claimed_by_other_inputs_is_409(make_training_jobs: Any) -> None:
    jobs = make_training_jobs(executor=ParkedExecutor())
    jobs.submit(UC, "v1", "en")
    with pytest.raises(TrainingError) as exc:
        jobs.submit(UC, "v1", "fr")
    assert exc.value.status_code == 409


def test_latest_is_reserved(make_training_jobs: Any) -> None:
    with pytest.raises(TrainingError) as exc:
        make_training_jobs().submit(UC, "latest", "en")
    assert exc.value.status_code == 422


def test_training_failure_is_recorded(make_training_jobs: Any) -> None:
    def broken(settings: Settings, plan: TrainingPlan) -> None:
        raise TrainingError("slot training failed; check Duckling availability", 503)

    jobs = make_training_jobs(train=broken)
    jobs.submit(UC, "v1", "en")
    record = jobs.status(UC, "v1")
    assert record is not None
    assert record["status"] == "failed"
    assert record["error"] == "slot training failed; check Duckling availability"
    assert record["evaluation"]["status"] == "skipped"


def test_evaluation_failure_keeps_model(make_training_jobs: Any) -> None:
    def broken(*_: Any) -> dict[str, Any]:
        raise ConnectionError("duckling down")

    jobs = make_training_jobs(evaluate=broken)
    jobs.submit(UC, "v1", "en")
    record = jobs.status(UC, "v1")
    assert record is not None
    assert record["status"] == "succeeded"
    assert record["evaluation"] == {"status": "failed", "error": "ConnectionError: duckling down"}


def test_interrupted_jobs_are_failed_on_startup(make_training_jobs: Any) -> None:
    jobs = make_training_jobs(executor=ParkedExecutor())
    jobs.submit(UC, "v1", "en")
    assert jobs.store.fail_interrupted() == 1
    record = jobs.status(UC, "v1")
    assert record is not None
    assert (record["status"], record["error"]) == ("failed", "interrupted")


def test_status_for_version_trained_without_job(make_training_jobs: Any) -> None:
    jobs = make_training_jobs()
    plan = TrainingPlan(
        use_case=None,  # type: ignore[arg-type]
        use_case_path=Path(),
        languages=["en"],
        language="en",
        version="cli",
        fingerprint="abc",
        input_checksums={},
        reused=False,
    )
    object.__setattr__(plan, "use_case", type("U", (), {"name": UC})())
    from conftest import fake_train

    fake_train(jobs.settings, plan)
    record = jobs.status(UC, "cli")
    assert record is not None
    assert record["status"] == "succeeded"
    assert record["evaluation"]["status"] == "skipped"
    assert jobs.status(UC, "missing") is None
