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


def test_submit_trains_evaluates_and_serves(
    tmp_path: Path, make_training_jobs: Any
) -> None:
    trained: list[str] = []
    jobs = make_training_jobs(on_trained=trained.append)

    submission = jobs.submit(UC, "v1", "en")

    assert not submission.reused
    assert submission.record["model"] == f"{UC}:v1"
    assert submission.record["status"] == "queued"
    final = jobs.status(UC, "v1")
    assert final is not None
    assert final["status"] == "succeeded"
    assert final["evaluation"]["status"] == "succeeded"
    assert final["evaluation"]["started_at"] and final["evaluation"]["finished_at"]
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
    assert record["evaluation"]["status"] == "failed"
    assert record["evaluation"]["error"] == "ConnectionError: duckling down"


def test_evaluation_is_queued_after_training_without_blocking_it(
    make_training_jobs: Any,
) -> None:
    """Training ends `succeeded` at once; the version's evaluation waits on its own worker."""
    trained: list[str] = []
    jobs = make_training_jobs(evaluation_executor=ParkedExecutor(), on_trained=trained.append)
    jobs.submit(UC, "v1", "en")
    jobs.submit(UC, "v2", "fr")  # not held up by v1's pending evaluation
    for version in ("v1", "v2"):
        record = jobs.status(UC, version)
        assert record is not None
        assert record["status"] == "succeeded"
        assert record["evaluation"]["status"] == "pending"
    assert trained == [UC, UC]


def test_interrupted_training_is_failed_on_startup(make_training_jobs: Any) -> None:
    jobs = make_training_jobs(executor=ParkedExecutor())
    jobs.submit(UC, "v1", "en")
    assert jobs.recover_interrupted() == 0  # nothing to evaluate
    record = jobs.status(UC, "v1")
    assert record is not None
    assert (record["status"], record["error"]) == ("failed", "interrupted")
    assert record["evaluation"]["status"] == "skipped"


def test_interrupted_evaluation_is_queued_again_on_startup(make_training_jobs: Any) -> None:
    parked = make_training_jobs(evaluation_executor=ParkedExecutor())
    parked.submit(UC, "v1", "en")
    # a record from before evaluation had its own worker
    legacy = parked.store.read(UC, "v1")
    assert legacy is not None
    parked.store.write(
        {**legacy, "version": "v2", "status": "evaluating", "evaluation": {"status": "running"}}
    )

    restarted = make_training_jobs()  # same artifacts dir, evaluations run inline
    assert restarted.recover_interrupted() == 2
    for version in ("v1", "v2"):
        record = restarted.status(UC, version)
        assert record is not None
        assert record["status"] == "succeeded"
        assert record["evaluation"]["status"] == "succeeded"
        assert (restarted.settings.artifacts_dir / UC / version / "evaluation.json").is_file()


def test_status_for_version_trained_without_job(make_training_jobs: Any) -> None:
    """Versions trained by the CLI or before async training have no job record."""
    jobs = make_training_jobs()
    version_dir = jobs.settings.artifacts_dir / UC / "cli"
    version_dir.mkdir(parents=True)
    (version_dir / "training.json").write_text(
        json.dumps({"languages": ["en"], "training_fingerprint": "abc", "created_at": "t0"})
    )
    record = jobs.status(UC, "cli")
    assert record is not None
    assert (record["status"], record["finished_at"]) == ("succeeded", "t0")
    assert record["evaluation"]["status"] == "skipped"
    assert jobs.status(UC, "missing") is None


# Invariant: every trained version has an evaluation.json, or an evaluation queued for it.


def _report(jobs: Any, version: str) -> Path:
    return jobs.settings.artifacts_dir / UC / version / "evaluation.json"


def test_failed_evaluation_is_retried_on_startup(make_training_jobs: Any) -> None:
    """A bug fixed after an evaluation failed: the next start evaluates the version again."""

    def broken(*_: Any) -> dict[str, Any]:
        raise FileNotFoundError("policy_topic.joblib")

    make_training_jobs(evaluate=broken).submit(UC, "v1", "en")
    restarted = make_training_jobs()  # fixed code, same artifacts dir
    assert restarted.recover_interrupted() == 1
    record = restarted.status(UC, "v1")
    assert record is not None
    assert record["evaluation"]["status"] == "succeeded"
    assert _report(restarted, "v1").is_file()


def test_version_trained_without_job_is_evaluated_on_startup(make_training_jobs: Any) -> None:
    jobs = make_training_jobs()
    version_dir = jobs.settings.artifacts_dir / UC / "cli"
    version_dir.mkdir(parents=True)
    (version_dir / "training.json").write_text(
        json.dumps({"languages": ["en"], "training_fingerprint": "abc", "created_at": "t0"})
    )
    assert jobs.recover_interrupted() == 1
    record = jobs.store.read(UC, "cli")  # a record now exists
    assert record is not None
    assert (record["status"], record["evaluation"]["status"]) == ("succeeded", "succeeded")
    assert _report(jobs, "cli").is_file()


def test_startup_skips_evaluated_and_failed_training(make_training_jobs: Any) -> None:
    def broken(settings: Settings, plan: TrainingPlan) -> None:
        raise TrainingError("boom", 500)

    calls: list[str] = []

    def counting(settings: Settings, use_case: Any, version: str, langs: list[str]) -> Any:
        calls.append(version)
        return {}

    make_training_jobs().submit(UC, "v1", "en")  # evaluated
    make_training_jobs(train=broken).submit(UC, "v2", "fr")  # never trained
    assert make_training_jobs(evaluate=counting).recover_interrupted() == 0
    assert calls == []


class CountingParkedExecutor(ParkedExecutor):
    def __init__(self) -> None:
        self.submitted = 0

    def submit(self, fn: Any, /, *args: Any, **kwargs: Any) -> Future[Any]:
        self.submitted += 1
        return super().submit(fn, *args, **kwargs)


def test_schedule_evaluation(make_training_jobs: Any) -> None:
    parked = CountingParkedExecutor()
    jobs = make_training_jobs(evaluation_executor=parked)
    assert jobs.schedule_evaluation(UC, "missing") is None  # not trained
    jobs.submit(UC, "v1", "en")  # evaluation queued, parked
    again = jobs.schedule_evaluation(UC, "v1")
    assert again is not None and again["evaluation"]["status"] == "pending"
    assert parked.submitted == 1  # not queued twice

    inline = make_training_jobs()  # same artifacts dir; evaluations run at once
    inline.store.update(UC, "v1", evaluation={"status": "failed"})
    record = inline.schedule_evaluation(UC, "v1")
    assert record is not None
    assert inline.status(UC, "v1")["evaluation"]["status"] == "succeeded"  # type: ignore[index]
    assert _report(inline, "v1").is_file()
