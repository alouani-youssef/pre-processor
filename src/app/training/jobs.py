"""Asynchronous training jobs.

Design: docs/superpowers/specs/2026-12-02-async-training-and-model-metrics-design.md

A job is identified by its model reference `<use_case>:<version>`. Records are JSON files
under `ARTIFACTS_DIR/.jobs/<use_case>/<version>.json`, so status survives restarts and is
shared by every process using the same artifacts directory.

Evaluation is its own asynchronous step: once a version is trained (and served) the job is
`succeeded` and the version's evaluation is queued on a separate worker, so the next
training never waits behind an evaluation. Its progress is the record's `evaluation`.

Invariant: every trained version (one with a `training.json` manifest) has an
`evaluation.json` report, or an evaluation queued for it. Training queues one; startup
queues one for every trained version without a report (interrupted, failed or never run);
`POST /v1/evaluate` and the evaluation CLI go through the same path and save the report.
"""

import json
import os
import tempfile
from collections.abc import Callable, Iterator
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx

from app.artifacts import artifact_version_dir, read_training_manifest
from app.core.contracts import UseCase
from app.evaluation.documents import evaluate_documents
from app.evaluation.end_to_end import evaluate_all
from app.inference.document import DocumentEngine
from app.inference.engine import default_extractor
from app.inference.reference import format_reference
from app.use_cases.catalog import load_registered_use_case
from settings import Settings

from .service import TrainingError, TrainingPlan, execute_training, plan_training, planning_lock

ACTIVE_STATUSES = ("queued", "training")
UNFINISHED_EVALUATIONS = ("pending", "running")
EVALUATION_FILE = "evaluation.json"

TrainFn = Callable[[Settings, TrainingPlan], None]
EvaluateFn = Callable[[Settings, UseCase, str, list[str]], dict[str, Any]]


def _now() -> str:
    return datetime.now(UTC).isoformat()


def evaluation_state(status: str, **fields: Any) -> dict[str, Any]:
    return {"status": status, "error": None, "started_at": None, "finished_at": None, **fields}


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, path)


class JobStore:
    """Filesystem-backed job records."""

    def __init__(self, artifacts_dir: Path) -> None:
        self.artifacts_dir = artifacts_dir
        self.root = artifacts_dir / ".jobs"

    def path(self, use_case: str, version: str) -> Path:
        return self.root / use_case / f"{version}.json"

    def read(self, use_case: str, version: str) -> dict[str, Any] | None:
        try:
            value = json.loads(self.path(use_case, version).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) else None

    def write(self, record: dict[str, Any]) -> dict[str, Any]:
        _write_json_atomic(self.path(record["use_case"], record["version"]), record)
        return record

    def update(self, use_case: str, version: str, **fields: Any) -> dict[str, Any]:
        record = self.read(use_case, version) or {}
        record.update(fields)
        return self.write(record)

    def records(self, use_case: str | None = None) -> Iterator[dict[str, Any]]:
        dirs = [self.root / use_case] if use_case else (
            sorted(p for p in self.root.iterdir() if p.is_dir()) if self.root.is_dir() else []
        )
        for directory in dirs:
            if not directory.is_dir():
                continue
            for file in sorted(directory.glob("*.json")):
                record = self.read(directory.name, file.stem)
                if record:
                    yield record

    def in_flight_version(self, use_case: str, fingerprint: str) -> str | None:
        for record in self.records(use_case):
            if (
                record.get("status") in ACTIVE_STATUSES
                and record.get("training_fingerprint") == fingerprint
            ):
                return str(record["version"])
        return None

    def reserved_fingerprint(self, use_case: str, version: str) -> str | None:
        record = self.read(use_case, version)
        if record and record.get("status") in ACTIVE_STATUSES:
            return str(record.get("training_fingerprint", ""))
        return None

    def recover_interrupted(self) -> list[tuple[str, str]]:
        """Fix records a stopped process left unfinished; return evaluations to run again.

        Unfinished training is `failed` (`interrupted`). A trained version whose evaluation
        never finished (`evaluating` is the pre-split status of that state) stays
        `succeeded`, with its evaluation back to `pending`.
        """
        to_evaluate: list[tuple[str, str]] = []
        for record in list(self.records()):
            status = record.get("status")
            evaluation = record.get("evaluation") or {}
            if status in ACTIVE_STATUSES:
                record.update(status="failed", error="interrupted", finished_at=_now())
                record["evaluation"] = evaluation_state("skipped")
            elif status == "evaluating" or (
                status == "succeeded" and evaluation.get("status") in UNFINISHED_EVALUATIONS
            ):
                record["status"] = "succeeded"
                record["finished_at"] = record.get("finished_at") or _now()
                record["evaluation"] = evaluation_state("pending")
                to_evaluate.append((record["use_case"], record["version"]))
            else:
                continue
            self.write(record)
        return to_evaluate


def save_evaluation_report(
    artifacts_dir: Path, use_case: str, version: str, report: dict[str, Any]
) -> Path:
    """Write the version's `evaluation.json`, the report `/v1/metrics` serves."""
    path = artifact_version_dir(artifacts_dir, use_case, version) / EVALUATION_FILE
    model = format_reference(use_case, version)
    _write_json_atomic(path, {"model": model, "evaluated_at": _now(), "report": report})
    return path


def trained_versions(artifacts_dir: Path) -> Iterator[tuple[str, str]]:
    """`(use_case, version)` of every version with a training manifest."""
    if not artifacts_dir.is_dir():
        return
    for use_case_dir in sorted(p for p in artifacts_dir.iterdir() if p.is_dir()):
        if use_case_dir.name.startswith("."):
            continue
        for version_dir in sorted(p for p in use_case_dir.iterdir() if p.is_dir()):
            if read_training_manifest(version_dir) is not None:
                yield use_case_dir.name, version_dir.name


def evaluate_version(
    settings: Settings, use_case: UseCase, version: str, languages: list[str]
) -> dict[str, Any]:
    """End-to-end evaluation of one version on each trained language's `eval.yaml`."""
    use_case_dir = settings.use_cases_dir / use_case.name
    eval_paths = {
        lang: use_case_dir / lang / "eval.yaml"
        for lang in languages
        if (use_case_dir / lang / "eval.yaml").is_file()
    }
    if not eval_paths:
        raise FileNotFoundError("no eval.yaml for the trained languages")
    if use_case.is_document:
        engine = DocumentEngine.from_artifacts(
            use_case,
            settings.artifacts_dir,
            version=version,
            languages=list(eval_paths),  # type: ignore[arg-type]
            encoders=settings.encoders,
        )
        return evaluate_documents(
            use_case=use_case,
            engine=engine,
            eval_paths=eval_paths,  # type: ignore[arg-type]
        )
    with httpx.Client(timeout=settings.duckling_timeout_seconds) as client:
        return evaluate_all(
            use_case=use_case,
            artifacts_dir=settings.artifacts_dir,
            version=version,
            eval_paths=eval_paths,  # type: ignore[arg-type]
            extract_fn=default_extractor(use_case, client, settings.duckling_url),
            calibrate=True,
        )


@dataclass(frozen=True)
class Submission:
    record: dict[str, Any]
    reused: bool


class TrainingJobs:
    """Plans training synchronously, runs it on one background worker, then evaluates each
    trained version on a second worker."""

    def __init__(
        self,
        settings: Settings,
        *,
        on_trained: Callable[[str], None] | None = None,
        executor: Executor | None = None,
        evaluation_executor: Executor | None = None,
        train: TrainFn = execute_training,
        evaluate: EvaluateFn = evaluate_version,
    ) -> None:
        self.settings = settings
        self.store = JobStore(settings.artifacts_dir)
        self._on_trained = on_trained
        self._executor = executor or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="training"
        )
        self._evaluation_executor = evaluation_executor or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="evaluation"
        )
        self._train = train
        self._evaluate = evaluate

    def submit(
        self,
        use_case_name: str,
        version: str | None = None,
        language: Literal["en", "fr", "all"] = "all",
    ) -> Submission:
        """Validate and queue; raises `TrainingError` with an HTTP status for bad requests."""
        self.settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
        with planning_lock(self.settings):
            plan = plan_training(
                settings=self.settings,
                use_case_name=use_case_name,
                version=version,
                language=language,
                in_flight=self.store.in_flight_version,
                reserved=self.store.reserved_fingerprint,
            )
            if plan.reused:
                status = self.status(plan.use_case.name, plan.version)
                assert status is not None
                return Submission(status, reused=True)
            record = self.store.write(
                {
                    "model": format_reference(plan.use_case.name, plan.version),
                    "use_case": plan.use_case.name,
                    "version": plan.version,
                    "status": "queued",
                    "languages": list(plan.languages),
                    "training_fingerprint": plan.fingerprint,
                    "submitted_at": _now(),
                    "started_at": None,
                    "finished_at": None,
                    "error": None,
                    "evaluation": evaluation_state("pending"),
                }
            )
        self._executor.submit(self._run, plan)
        return Submission(record, reused=False)

    def status(self, use_case: str, version: str) -> dict[str, Any] | None:
        """Job record, or a synthesized `succeeded` record for versions trained without one."""
        record = self.store.read(use_case, version)
        if record is not None:
            return record
        version_dir = artifact_version_dir(self.settings.artifacts_dir, use_case, version)
        manifest = read_training_manifest(version_dir)
        if manifest is None:
            return None
        evaluated = (version_dir / EVALUATION_FILE).is_file()
        return {
            "model": format_reference(use_case, version),
            "use_case": use_case,
            "version": version,
            "status": "succeeded",
            "languages": manifest.get("languages", []),
            "training_fingerprint": manifest.get("training_fingerprint"),
            "submitted_at": None,
            "started_at": None,
            "finished_at": manifest.get("created_at"),
            "error": None,
            "evaluation": evaluation_state("succeeded" if evaluated else "skipped"),
        }

    def _run(self, plan: TrainingPlan) -> None:
        uc, version = plan.use_case.name, plan.version
        self.store.update(uc, version, status="training", started_at=_now())
        try:
            self._train(self.settings, plan)
        except Exception as exc:
            detail = str(exc) if isinstance(exc, TrainingError) else type(exc).__name__
            self.store.update(
                uc,
                version,
                status="failed",
                error=detail,
                finished_at=_now(),
                evaluation=evaluation_state("skipped"),
            )
            return

        if self._on_trained is not None:
            try:
                self._on_trained(uc)  # serve the new model before evaluating it
            except Exception:
                pass
        self.store.update(uc, version, status="succeeded", finished_at=_now())
        self._queue_evaluation(uc, version, plan.use_case)  # every trained version is evaluated

    def schedule_evaluation(
        self, use_case_name: str, version: str, use_case: UseCase | None = None
    ) -> dict[str, Any] | None:
        """Queue the end-to-end evaluation of a trained version and return its record.

        The single way to evaluate a version: the report always lands in `evaluation.json`.
        A version trained without a job (CLI, older versions) gets a record from its manifest.
        Returns None if the version is not trained; an evaluation already queued or running
        is not queued twice.
        """
        record = self.status(use_case_name, version)
        if record is None or record.get("status") != "succeeded":
            return None
        if (record.get("evaluation") or {}).get("status") in UNFINISHED_EVALUATIONS:
            return record
        return self._queue_evaluation(use_case_name, version, use_case)

    def _queue_evaluation(
        self, use_case_name: str, version: str, use_case: UseCase | None = None
    ) -> dict[str, Any]:
        record = self.status(use_case_name, version) or {}
        record = self.store.write({**record, "evaluation": evaluation_state("pending")})
        self._evaluation_executor.submit(self._run_evaluation, use_case_name, version, use_case)
        return record

    def recover_interrupted(self) -> int:
        """On startup: fail interrupted training, then queue an evaluation for every trained
        version without a report (interrupted, failed after a since-fixed bug, or never run).

        Returns the number of evaluations queued.
        """
        interrupted = self.store.recover_interrupted()
        artifacts = self.settings.artifacts_dir
        unreported = [
            (uc, version)
            for uc, version in trained_versions(artifacts)
            if not (artifact_version_dir(artifacts, uc, version) / EVALUATION_FILE).is_file()
        ]
        queued = 0
        for use_case_name, version in dict.fromkeys([*interrupted, *unreported]):
            record = self.status(use_case_name, version)
            if record is None or record.get("status") != "succeeded":
                continue  # failed training: nothing to evaluate
            self._queue_evaluation(use_case_name, version)  # a pending one died with the process
            queued += 1
        return queued

    def _run_evaluation(
        self, uc: str, version: str, use_case: UseCase | None = None
    ) -> None:
        record = self.status(uc, version) or {}
        started = _now()
        self.store.update(uc, version, evaluation=evaluation_state("running", started_at=started))
        try:
            if use_case is None:
                use_case = load_registered_use_case(self.settings.use_cases_dir, uc)
            report = self._evaluate(self.settings, use_case, version, list(record["languages"]))
            save_evaluation_report(self.settings.artifacts_dir, uc, version, report)
            evaluation = evaluation_state("succeeded", started_at=started, finished_at=_now())
        except Exception as exc:
            evaluation = evaluation_state(
                "failed",
                error=f"{type(exc).__name__}: {exc}",
                started_at=started,
                finished_at=_now(),
            )
        self.store.update(uc, version, evaluation=evaluation)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._evaluation_executor.shutdown(wait=False, cancel_futures=True)
