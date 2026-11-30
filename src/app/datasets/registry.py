"""Immutable dataset versions recorded in Postgres (spec §9.2: immutable version records).

A file's content is identified by its SHA-256. Registering the same content again returns the
existing record; new content must come with a new version label; rows are never updated.
"""

import hashlib
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import PreProcessorError
from app.persistence.models import Dataset, DatasetVersion


class DatasetVersionConflict(PreProcessorError):
    """A version label or a content checksum is already recorded with something else."""


def file_checksum(path: Path) -> str:
    return bytes_checksum(path.read_bytes())


def bytes_checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _find(session: Session, model: Any, **by: Any) -> Any:
    return session.scalars(select(model).filter_by(**by)).one_or_none()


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
    fields: dict[str, Any] = dict(
        name=name,
        language=language,
        split=split,
        version=version,
        checksum=checksum,
        example_count=example_count,
        entity_schema_version=entity_schema_version,
        report=report,
    )
    try:
        return _register(session, **fields)
    except IntegrityError:
        # Another process recorded the same dataset or version between our check and insert:
        # start over against the now-visible rows (same content → that record; else conflict).
        session.rollback()
        return _register(session, **fields)


def _register(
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
    dataset = _find(session, Dataset, name=name, language=language, split=split)
    if dataset is None:
        dataset = Dataset(name=name, language=language, split=split)
        session.add(dataset)
        session.flush()

    by_checksum = _find(session, DatasetVersion, dataset_id=dataset.id, checksum=checksum)
    if by_checksum is not None:
        if by_checksum.version != version:
            raise DatasetVersionConflict(
                f"{name}/{language}/{split}: the same content is already recorded as "
                f"version {by_checksum.version}"
            )
        existing: DatasetVersion = by_checksum
        return existing

    if _find(session, DatasetVersion, dataset_id=dataset.id, version=version):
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
