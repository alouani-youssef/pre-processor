"""Coordinated, idempotent training for one use case and model version."""

import fcntl
import json
import re
import shutil
import tempfile
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import yaml

from app.artifacts import (
    artifact_version_dir,
    matching_artifact_version,
    new_model_version,
    read_training_manifest,
    training_fingerprint,
)
from app.classification.training import main as train_classifiers
from app.core.contracts import LanguageCode, UseCase
from app.datasets.validation import validate, validate_split
from app.documents.training import main as train_documents
from app.inference.reference import LATEST, VERSION_PATTERN
from app.slots.training import main as train_slots
from app.use_cases.catalog import (
    UseCaseNotFoundError,
    load_registered_use_case,
    use_case_def_path,
)
from settings import Settings


class TrainingError(Exception):
    """Training request failed with an HTTP-compatible status code."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class TrainingPlan:
    """Everything decided synchronously before a training job is queued."""

    use_case: UseCase
    use_case_path: Path
    languages: list[LanguageCode]
    language: Literal["en", "fr", "all"]
    version: str
    fingerprint: str
    input_checksums: dict[str, str]
    reused: bool  # an existing version or in-flight job already has these inputs

    @property
    def use_case_dir(self) -> Path:
        return self.use_case_path.parent


def _version_is_valid(version: str) -> bool:
    # `latest` is reserved: in a model reference it means the active version.
    return version != LATEST and bool(re.fullmatch(VERSION_PATTERN, version))


def _validate_datasets(
    use_case_dir: Path, languages: list[LanguageCode], use_case: UseCase
) -> None:
    for language in languages:
        paths = {split: use_case_dir / language / f"{split}.yaml" for split in ("train", "eval")}
        try:
            raw = {
                split: yaml.safe_load(path.read_text(encoding="utf-8"))
                for split, path in paths.items()
            }
        except OSError as exc:
            raise TrainingError(f"dataset is missing or unreadable: {exc.filename}", 404) from exc
        except yaml.YAMLError as exc:
            raise TrainingError(f"{language}: invalid dataset YAML", 422) from exc
        issues = [
            *validate(raw["train"], use_case),
            *validate(raw["eval"], use_case),
            *validate_split(raw["train"], raw["eval"]),
        ]
        errors = [issue for issue in issues if issue.severity == "error"]
        if errors:
            raise TrainingError(f"{language}: {len(errors)} dataset validation errors", 422)


@contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def planning_lock(settings: Settings) -> AbstractContextManager[None]:
    """Short lock held while a version is chosen and its job record written."""
    return _file_lock(settings.artifacts_dir / ".planning.lock")


def plan_training(
    *,
    settings: Settings,
    use_case_name: str,
    version: str | None = None,
    language: Literal["en", "fr", "all"] = "all",
    in_flight: Callable[[str, str], str | None] = lambda _uc, _fp: None,
    reserved: Callable[[str, str], str | None] = lambda _uc, _v: None,
) -> TrainingPlan:
    """Validate a request and pick its version. Call under `planning_lock`.

    `in_flight(use_case, fingerprint)` returns the version of a queued/running job with the
    same inputs; `reserved(use_case, version)` returns the fingerprint of a job that already
    claimed that version. Both let concurrent submissions reuse or reject without training.
    """
    try:
        use_case_path = use_case_def_path(settings.use_cases_dir, use_case_name)
        use_case = load_registered_use_case(settings.use_cases_dir, use_case_name)
    except UseCaseNotFoundError as exc:
        raise TrainingError(f"use case not found: {use_case_name}", 404) from exc
    except Exception as exc:
        raise TrainingError(f"invalid use case: {use_case_name}: {exc}", 422) from exc
    use_case_dir = use_case_path.parent

    languages: list[LanguageCode] = (
        list(use_case.languages)
        if language == "all"
        else [language]  # type: ignore[list-item]
    )
    if any(lang not in use_case.languages for lang in languages):
        raise TrainingError("requested language is not configured for this use case", 422)
    if version is not None and not _version_is_valid(version):
        raise TrainingError("invalid model version", 422)
    try:
        fingerprint, input_checksums = training_fingerprint(
            use_case_path, use_case_dir, list(languages)
        )
    except OSError as exc:
        raise TrainingError(
            f"training dataset is missing or unreadable: {exc.filename}", 404
        ) from exc

    def plan(selected: str, reused: bool) -> TrainingPlan:
        return TrainingPlan(
            use_case=use_case,
            use_case_path=use_case_path,
            languages=languages,
            language=language,
            version=selected,
            fingerprint=fingerprint,
            input_checksums=input_checksums,
            reused=reused,
        )

    matched = matching_artifact_version(settings.artifacts_dir, use_case.name, fingerprint)
    matched = matched or in_flight(use_case.name, fingerprint)
    if matched is not None:
        return plan(matched, True)

    selected_version = version or new_model_version()
    target = artifact_version_dir(settings.artifacts_dir, use_case.name, selected_version)
    # Fingerprint already bound to this version: by a trained directory or a queued job.
    claimed: str | None
    if target.exists():
        existing = read_training_manifest(target) or {}
        claimed = str(existing.get("training_fingerprint", ""))
    else:
        claimed = reserved(use_case.name, selected_version)
    if claimed is not None:
        if claimed == fingerprint:
            return plan(selected_version, True)
        raise TrainingError(
            f"model version already exists with different training inputs: {selected_version}",
            409,
        )

    _validate_datasets(use_case_dir, languages, use_case)
    return plan(selected_version, False)


def execute_training(settings: Settings, plan: TrainingPlan) -> None:
    """Train classifiers and slots for a plan and publish the version atomically (slow)."""
    target = artifact_version_dir(settings.artifacts_dir, plan.use_case.name, plan.version)
    with _file_lock(settings.artifacts_dir / ".training.lock"):
        if target.exists():
            raise TrainingError(f"model version already exists: {plan.version}", 409)
        staging_root = Path(tempfile.mkdtemp(prefix=".training-", dir=settings.artifacts_dir))
        staged_version = artifact_version_dir(staging_root, plan.use_case.name, plan.version)
        common = [
            "--use-case",
            str(plan.use_case_path),
            "--root",
            str(plan.use_case_dir),
            "--language",
            plan.language,
            "--version",
            plan.version,
            "--out",
            str(staging_root),
        ]
        try:
            if plan.use_case.is_document:
                encoders = json.dumps({k: str(v) for k, v in settings.encoders.items()})
                if train_documents([*common, "--encoders", encoders]) != 0:
                    raise TrainingError("document label training failed", 503)
            else:
                if train_classifiers(common) != 0:
                    raise TrainingError("classifier training failed", 503)
                if train_slots([*common, "--duckling-url", settings.duckling_url]) != 0:
                    raise TrainingError("slot training failed; check Duckling availability", 503)

            manifest = {
                "model_version": plan.version,
                "use_case": plan.use_case.name,
                "ontology_version": plan.use_case.version,
                "languages": plan.languages,
                "training_fingerprint": plan.fingerprint,
                "input_checksums": plan.input_checksums,
                "created_at": datetime.now(UTC).isoformat(),
            }
            if plan.use_case.is_document:
                manifest["kind"] = "document"
            staged_version.mkdir(parents=True, exist_ok=True)
            (staged_version / "training.json").write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            staged_version.rename(target)
        finally:
            shutil.rmtree(staging_root, ignore_errors=True)
