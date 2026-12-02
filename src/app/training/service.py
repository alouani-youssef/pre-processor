"""Coordinated, idempotent training for one use case and model version."""

import fcntl
import json
import re
import shutil
import tempfile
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
from app.slots.training import main as train_slots
from app.use_cases.loader import load_use_case
from settings import Settings


class TrainingError(Exception):
    """Training request failed with an HTTP-compatible status code."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class TrainingResult:
    version: str
    trained: bool
    fingerprint: str


def _version_is_valid(version: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,99}", version))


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


def run_training(
    *,
    settings: Settings,
    use_case_name: str,
    version: str | None = None,
    language: Literal["en", "fr", "all"] = "all",
) -> TrainingResult:
    """Train classifiers and slots once per unique train-data/use-case fingerprint."""
    registry_root = settings.use_cases_dir.resolve()
    use_case_dir = settings.use_cases_dir / use_case_name
    resolved_dir = use_case_dir.resolve()
    if (
        not use_case_dir.is_dir()
        or resolved_dir.parent != registry_root
        or not resolved_dir.is_relative_to(registry_root)
    ):
        raise TrainingError(f"use case not found: {use_case_name}", 404)
    use_case_path = use_case_dir / "def.yaml"
    if not use_case_path.is_file():
        raise TrainingError(f"use case not found: {use_case_name}", 404)
    try:
        use_case = load_use_case(use_case_path)
    except Exception as exc:
        raise TrainingError(f"invalid use case: {use_case_name}", 422) from exc

    languages: list[LanguageCode] = (
        list(use_case.languages)
        if language == "all"
        else [language]  # type: ignore[list-item]
    )
    if any(lang not in use_case.languages for lang in languages):
        raise TrainingError("requested language is not configured for this use case", 422)
    try:
        fingerprint, input_checksums = training_fingerprint(
            use_case_path, use_case_dir, languages
        )
    except OSError as exc:
        raise TrainingError(f"training dataset is missing or unreadable: {exc.filename}", 404) from exc

    if version is not None and not _version_is_valid(version):
        raise TrainingError("invalid model version", 422)

    settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
    lock_path = settings.artifacts_dir / ".training.lock"
    with lock_path.open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            matched = matching_artifact_version(settings.artifacts_dir, use_case.name, fingerprint)
            if matched is not None:
                return TrainingResult(matched, False, fingerprint)

            selected_version = version or new_model_version()
            target = artifact_version_dir(settings.artifacts_dir, use_case.name, selected_version)
            if target.exists():
                existing = read_training_manifest(target)
                if existing and existing.get("training_fingerprint") == fingerprint:
                    return TrainingResult(selected_version, False, fingerprint)
                raise TrainingError(
                    f"model version already exists with different training inputs: {selected_version}",
                    409,
                )

            _validate_datasets(use_case_dir, languages, use_case)

            staging_root = Path(
                tempfile.mkdtemp(prefix=".training-", dir=settings.artifacts_dir)
            )
            staged_version = artifact_version_dir(staging_root, use_case.name, selected_version)
            common = [
                "--use-case",
                str(use_case_path),
                "--root",
                str(use_case_dir),
                "--language",
                language,
                "--version",
                selected_version,
                "--out",
                str(staging_root),
            ]
            try:
                if train_classifiers(common) != 0:
                    raise TrainingError("classifier training failed", 503)
                if train_slots([*common, "--duckling-url", settings.duckling_url]) != 0:
                    raise TrainingError("slot training failed; check Duckling availability", 503)

                manifest = {
                    "model_version": selected_version,
                    "use_case": use_case.name,
                    "ontology_version": use_case.version,
                    "languages": languages,
                    "training_fingerprint": fingerprint,
                    "input_checksums": input_checksums,
                    "created_at": datetime.now(UTC).isoformat(),
                }
                staged_version.mkdir(parents=True, exist_ok=True)
                (staged_version / "training.json").write_text(
                    json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                target.parent.mkdir(parents=True, exist_ok=True)
                staged_version.rename(target)
            finally:
                shutil.rmtree(staging_root, ignore_errors=True)
            return TrainingResult(selected_version, True, fingerprint)
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
