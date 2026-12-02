"""Immutable model package builder and verifier (spec §7.5)."""

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.artifacts import artifact_version_dir
from app.core.contracts import LanguageCode, UseCase
from app.core.exceptions import PreProcessorError
from app.extraction.aggregation import DEFAULT_PRECEDENCE
from app.extraction.candidates import BLANKED_TYPES

CLASSIFIER_FILES = ("intent.joblib", "policy_topic.joblib", "feedback_rating.joblib")


class PackageError(PreProcessorError):
    """Raised when building or verifying a model package fails."""


class FileChecksum(BaseModel):
    model_config = ConfigDict(frozen=True)

    sha256: str
    size_bytes: int


class PackageManifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: str
    use_case: str
    ontology_version: int
    languages: list[LanguageCode]
    created_at: str
    files: dict[str, FileChecksum]


def _sha256_file(path: Path) -> FileChecksum:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
            size += len(chunk)
    return FileChecksum(sha256=h.hexdigest(), size_bytes=size)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def manifest_checksum(package_dir: Path) -> str:
    """Return SHA-256 hex digest of `manifest.json`."""
    manifest_path = package_dir / "manifest.json"
    if not manifest_path.is_file():
        raise PackageError(f"missing manifest.json in {package_dir}")
    return hashlib.sha256(manifest_path.read_bytes()).hexdigest()


def build_package(
    *,
    version: str,
    use_case: UseCase,
    artifacts_dir: Path,
    packages_dir: Path,
    evaluation: dict[str, Any] | None = None,
    preprocessing: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> tuple[Path, PackageManifest]:
    """Assemble an immutable model package directory with SHA-256 manifest."""
    if not version.strip() or "/" in version or "\\" in version:
        raise PackageError(f"invalid package version: {version!r}")

    package_dir = packages_dir / use_case.name / version
    if package_dir.exists():
        raise PackageError(
            f"package {use_case.name}/{version} already exists at {package_dir}; "
            "packages are immutable"
        )

    package_dir.mkdir(parents=True, exist_ok=False)
    try:
        _write_json(package_dir / "ontology.json", use_case.model_dump(mode="json"))
        _write_json(
            package_dir / "preprocessing.json",
            preprocessing
            or {
                "languages": list(use_case.languages),
                "language_threshold": use_case.thresholds.language,
            },
        )
        _write_json(
            package_dir / "extraction-rules.json",
            {
                "precedence": list(DEFAULT_PRECEDENCE),
                "blanked_types": sorted(BLANKED_TYPES),
                "entities": [e.model_dump(mode="json") for e in use_case.entities],
            },
        )

        for lang in use_case.languages:
            version_dir = artifact_version_dir(artifacts_dir, use_case.name, version)
            cls_src = version_dir / "classifiers" / lang
            cls_dst = package_dir / "intent-model" / lang
            cls_dst.mkdir(parents=True, exist_ok=True)
            for fname in CLASSIFIER_FILES:
                src_file = cls_src / fname
                if not src_file.is_file():
                    raise PackageError(f"missing classifier artifact: {src_file}")
                shutil.copy2(src_file, cls_dst / fname)

            slot_src = version_dir / "slots" / lang / "model"
            slot_dst = package_dir / "slot-model" / lang / "model"
            if not slot_src.is_dir():
                raise PackageError(f"missing slot model directory: {slot_src}")
            shutil.copytree(slot_src, slot_dst)

        eval_payload = evaluation if evaluation is not None else {}
        _write_json(package_dir / "evaluation.json", eval_payload)

        thresholds = eval_payload.get(
            "recommended_thresholds",
            {
                "language": use_case.thresholds.language,
                "intent": use_case.thresholds.intent,
                "slot": use_case.thresholds.slot,
            },
        )
        meta_payload = {
            "version": version,
            "use_case": use_case.name,
            "ontology_version": use_case.version,
            "thresholds": thresholds,
            **(metadata or {}),
        }
        _write_json(package_dir / "metadata.json", meta_payload)

        files: dict[str, FileChecksum] = {}
        for path in sorted(p for p in package_dir.rglob("*") if p.is_file()):
            rel = path.relative_to(package_dir).as_posix()
            files[rel] = _sha256_file(path)

        manifest = PackageManifest(
            version=version,
            use_case=use_case.name,
            ontology_version=use_case.version,
            languages=list(use_case.languages),
            created_at=datetime.now(UTC).isoformat(),
            files=files,
        )
        _write_json(package_dir / "manifest.json", manifest.model_dump(mode="json"))
        return package_dir, manifest
    except Exception:
        shutil.rmtree(package_dir, ignore_errors=True)
        raise


def verify_package(package_dir: Path) -> PackageManifest:
    """Verify every file in `manifest.json` exists and matches its recorded SHA-256."""
    manifest_path = package_dir / "manifest.json"
    if not manifest_path.is_file():
        raise PackageError(f"missing manifest.json in {package_dir}")

    try:
        manifest = PackageManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PackageError(f"invalid manifest.json in {package_dir}: {exc}") from exc

    for rel, expected in manifest.files.items():
        target = package_dir / rel
        if not target.is_file():
            raise PackageError(f"missing package file: {rel}")
        actual = _sha256_file(target)
        if actual != expected:
            raise PackageError(
                f"checksum mismatch for {rel}: expected {expected.sha256}, got {actual.sha256}"
            )
    return manifest
