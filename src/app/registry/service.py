"""Model registry operations: register, publish, rollback, and query deployments."""

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import PreProcessorError
from app.packaging import manifest_checksum, verify_package
from app.persistence.models import Deployment, ModelArtifact, ModelVersion


class RegistryError(PreProcessorError):
    """Raised on registry conflicts, missing versions, or invalid rollback targets."""


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return dict(json.loads(path.read_text(encoding="utf-8")))


def register_package(session: Session, package_dir: Path) -> ModelVersion:
    """Verify an immutable package and record its version and artifacts in Postgres."""
    manifest = verify_package(package_dir)
    checksum = manifest_checksum(package_dir)

    existing = session.scalars(
        select(ModelVersion).filter_by(use_case=manifest.use_case, version=manifest.version)
    ).one_or_none()
    if existing is not None:
        if existing.checksum != checksum:
            raise RegistryError(
                f"{manifest.use_case}/{manifest.version} is already registered with a "
                "different checksum; packages are immutable"
            )
        return existing

    record = ModelVersion(
        use_case=manifest.use_case,
        version=manifest.version,
        ontology_version=manifest.ontology_version,
        package_path=str(package_dir.resolve()),
        checksum=checksum,
        metadata_json=_read_json(package_dir / "metadata.json"),
        evaluation_json=_read_json(package_dir / "evaluation.json"),
    )
    session.add(record)
    session.flush()

    for rel, fc in manifest.files.items():
        session.add(
            ModelArtifact(
                model_version_id=record.id,
                relative_path=rel,
                checksum=fc.sha256,
                size_bytes=fc.size_bytes,
            )
        )
    session.commit()
    session.refresh(record)
    return record


def get_active_deployment(
    session: Session, use_case: str, *, environment: str = "default"
) -> Deployment | None:
    """Return the active deployment for `(use_case, environment)`, if any."""
    return session.scalars(
        select(Deployment).filter_by(use_case=use_case, environment=environment, active=True)
    ).one_or_none()


def list_versions(session: Session, use_case: str) -> list[ModelVersion]:
    """List registered model versions for `use_case`, newest first."""
    return list(
        session.scalars(
            select(ModelVersion)
            .filter_by(use_case=use_case)
            .order_by(ModelVersion.created_at.desc(), ModelVersion.id.desc())
        )
    )


def publish(
    session: Session,
    use_case: str,
    version: str,
    *,
    environment: str = "default",
    deployed_by: str = "cli",
) -> Deployment:
    """Activate a registered model version for `(use_case, environment)`."""
    target = session.scalars(
        select(ModelVersion).filter_by(use_case=use_case, version=version)
    ).one_or_none()
    if target is None:
        raise RegistryError(f"model version {use_case}/{version} is not registered")

    current = get_active_deployment(session, use_case, environment=environment)
    if current is not None:
        if current.model_version_id == target.id:
            return current
        current.active = False

    deployment = Deployment(
        use_case=use_case,
        environment=environment,
        model_version_id=target.id,
        previous_deployment_id=current.id if current is not None else None,
        active=True,
        deployed_by=deployed_by,
    )
    session.add(deployment)
    session.commit()
    session.refresh(deployment)
    return deployment


def rollback(
    session: Session,
    use_case: str,
    *,
    environment: str = "default",
    target_version: str | None = None,
    deployed_by: str = "cli",
) -> Deployment:
    """Roll back the active deployment to `target_version` or the previous deployment."""
    current = get_active_deployment(session, use_case, environment=environment)
    if current is None:
        raise RegistryError(f"no active deployment for {use_case} ({environment})")

    if target_version is not None:
        return publish(
            session,
            use_case,
            target_version,
            environment=environment,
            deployed_by=deployed_by,
        )

    if current.previous_deployment_id is None:
        raise RegistryError(
            f"no previous deployment to roll back to for {use_case} ({environment})"
        )

    previous = session.get(Deployment, current.previous_deployment_id)
    if previous is None:
        raise RegistryError("previous deployment record not found")

    current.active = False
    restored = Deployment(
        use_case=use_case,
        environment=environment,
        model_version_id=previous.model_version_id,
        previous_deployment_id=current.id,
        active=True,
        deployed_by=deployed_by,
    )
    session.add(restored)
    session.commit()
    session.refresh(restored)
    return restored
