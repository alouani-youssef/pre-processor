"""Helpers for versioned model artifact directories."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def artifact_version_dir(artifacts_dir: Path, use_case_name: str, version: str) -> Path:
    """Return the directory containing one use case's complete model version."""
    return artifacts_dir / use_case_name / version


def training_fingerprint(
    use_case_path: Path, dataset_root: Path, languages: list[str]
) -> tuple[str, dict[str, str]]:
    """Hash ontology and train dataset bytes; eval data intentionally does not affect training."""
    checksums = {"use_case": hashlib.sha256(use_case_path.read_bytes()).hexdigest()}
    for language in sorted(languages):
        path = dataset_root / language / "train.yaml"
        checksums[f"train:{language}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    stable = json.dumps(checksums, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(stable).hexdigest(), checksums


def new_model_version() -> str:
    """Generate a filesystem-safe, sortable model version."""
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


def read_training_manifest(version_dir: Path) -> dict[str, Any] | None:
    path = version_dir / "training.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def matching_artifact_version(
    artifacts_dir: Path, use_case_name: str, fingerprint: str
) -> str | None:
    use_case_dir = artifacts_dir / use_case_name
    if not use_case_dir.is_dir():
        return None
    candidates = []
    for version_dir in use_case_dir.iterdir():
        if not version_dir.is_dir():
            continue
        manifest = read_training_manifest(version_dir)
        if manifest and manifest.get("training_fingerprint") == fingerprint:
            candidates.append((str(manifest.get("created_at", "")), version_dir.name))
    return max(candidates)[1] if candidates else None


def servable_languages(version_dir: Path, languages: list[str]) -> list[str]:
    """Languages from `languages` that this version declares and has complete models for."""
    manifest = read_training_manifest(version_dir)
    if not manifest:
        return []
    declared = set(manifest.get("languages", []))
    return [
        lang
        for lang in languages
        if lang in declared
        and (version_dir / "classifiers" / lang / "intent.joblib").is_file()
        and (version_dir / "slots" / lang / "model").is_dir()
    ]


def best_servable_artifact_version(
    artifacts_dir: Path, use_case_name: str, languages: list[str]
) -> tuple[str, list[str]] | None:
    """Pick the version covering the most languages, newest first among equals.

    A version trained for a subset of languages (e.g. `language="en"`) is still servable;
    preferring coverage keeps a newer partial retrain from silently dropping a language.
    """
    use_case_dir = artifacts_dir / use_case_name
    if not use_case_dir.is_dir():
        return None
    candidates = []
    for version_dir in use_case_dir.iterdir():
        if not version_dir.is_dir():
            continue
        served = servable_languages(version_dir, languages)
        if served:
            created = str((read_training_manifest(version_dir) or {}).get("created_at", ""))
            candidates.append((len(served), created, version_dir.name, served))
    if not candidates:
        return None
    _, _, version, served = max(candidates)
    return version, served


def latest_artifact_version(
    artifacts_dir: Path, use_case_name: str, languages: list[str]
) -> str | None:
    use_case_dir = artifacts_dir / use_case_name
    if not use_case_dir.is_dir():
        return None
    candidates = []
    for version_dir in use_case_dir.iterdir():
        if not version_dir.is_dir():
            continue
        manifest = read_training_manifest(version_dir)
        if not manifest:
            continue
        declared = set(manifest.get("languages", []))
        if not set(languages).issubset(declared):
            continue
        if all(
            (version_dir / "classifiers" / lang / "intent.joblib").is_file()
            and (version_dir / "slots" / lang / "model").is_dir()
            for lang in languages
        ):
            candidates.append((str(manifest.get("created_at", "")), version_dir.name))
    return max(candidates)[1] if candidates else None
