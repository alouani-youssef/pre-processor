"""Immutable dataset versions recorded in Postgres (spec §9.2: immutable version records).

A file's content is identified by its SHA-256. Registering the same content again returns the
existing record; new content must come with a new version label; rows are never updated.
"""

import hashlib
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import PreProcessorError
from app.persistence.models import Dataset, DatasetVersion


class DatasetVersionConflict(PreProcessorError):
    """A version label or a content checksum is already recorded with something else."""


def file_checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def register(
    session: Session,
    *,
    name: str,
    language: str,
    split: str,
    version: str,
    checksum: str,
    example_count: int,
    entity_schema_version: int | None,
    report: dict[str, Any],
) -> DatasetVersion:
    dataset = session.scalars(
        select(Dataset).filter_by(name=name, language=language, split=split)
    ).one_or_none()
    if dataset is None:
        dataset = Dataset(name=name, language=language, split=split)
        session.add(dataset)
        session.flush()

    by_checksum = session.scalars(
        select(DatasetVersion).filter_by(dataset_id=dataset.id, checksum=checksum)
    ).one_or_none()
    if by_checksum is not None:
        if by_checksum.version != version:
            raise DatasetVersionConflict(
                f"{name}/{language}/{split}: the same content is already recorded as "
                f"version {by_checksum.version}"
            )
        return by_checksum

    if session.scalars(
        select(DatasetVersion).filter_by(dataset_id=dataset.id, version=version)
    ).one_or_none():
        raise DatasetVersionConflict(
            f"{name}/{language}/{split}: version {version} is already recorded with other "
            "content; bump the dataset version"
        )

    record = DatasetVersion(
        dataset_id=dataset.id,
        version=version,
        checksum=checksum,
        example_count=example_count,
        entity_schema_version=entity_schema_version,
        report=report,
    )
    session.add(record)
    session.commit()
    return record
