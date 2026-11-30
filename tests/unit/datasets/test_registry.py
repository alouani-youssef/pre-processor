from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.datasets.registry import DatasetVersionConflict, file_checksum, register
from app.persistence.db import Base
from app.persistence.models import Dataset, DatasetVersion


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def reg(session: Session, version: str = "1.5", checksum: str = "a" * 64) -> DatasetVersion:
    return register(
        session,
        name="reservation_management",
        language="en",
        split="train",
        version=version,
        checksum=checksum,
        example_count=620,
        entity_schema_version=3,
        report={"errors": 0, "warnings": 2},
    )


def test_first_registration_creates_dataset_and_version(session: Session) -> None:
    record = reg(session)
    assert (record.version, record.example_count, record.report["warnings"]) == ("1.5", 620, 2)
    assert session.scalars(select(Dataset)).one().split == "train"


def test_same_content_is_idempotent(session: Session) -> None:
    first = reg(session)
    again = reg(session)
    assert again.id == first.id
    assert len(session.scalars(select(DatasetVersion)).all()) == 1


def test_new_content_needs_a_new_version(session: Session) -> None:
    reg(session)
    with pytest.raises(DatasetVersionConflict, match="version 1.5 .* already recorded"):
        reg(session, checksum="b" * 64)
    second = reg(session, version="1.6", checksum="b" * 64)
    assert second.version == "1.6"
    assert len(session.scalars(select(DatasetVersion)).all()) == 2


def test_same_content_under_another_label_is_rejected(session: Session) -> None:
    reg(session)
    with pytest.raises(DatasetVersionConflict, match="same content .* version 1.5"):
        reg(session, version="1.6")


def test_datasets_are_separate_per_language_and_split(session: Session) -> None:
    reg(session)
    register(
        session,
        name="reservation_management",
        language="fr",
        split="train",
        version="1.5",
        checksum="a" * 64,
        example_count=642,
        entity_schema_version=3,
        report={},
    )
    assert len(session.scalars(select(Dataset)).all()) == 2


def test_file_checksum(tmp_path: Path) -> None:
    p = tmp_path / "d.yaml"
    p.write_bytes(b"abc")
    assert file_checksum(p) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_concurrent_duplicate_returns_existing(tmp_path: Path, monkeypatch: Any) -> None:
    """Another process inserts the same content between our check and our insert."""
    import app.datasets.registry as registry

    engine = create_engine(f"sqlite:///{tmp_path / 'r.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as a, Session(engine) as b:
        first = reg(a)
        real = registry._find
        stale = {"left": 1}  # b's first check misses the row a just inserted

        def find(session: Session, model: Any, **by: Any) -> Any:
            if session is b and stale["left"]:
                stale["left"] -= 1
                return None
            return real(session, model, **by)

        monkeypatch.setattr(registry, "_find", find)
        again = reg(b)
        assert again.id == first.id
