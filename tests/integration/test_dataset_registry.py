"""Against the real Postgres (`docker compose up -d postgres`).

Uses a throwaway dataset name and deletes its own rows: it must never leave records next
to the real datasets (an earlier version did, and `register` then returned the test's row).
"""

import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.datasets.registry import file_checksum, register
from app.persistence.db import create_db_engine
from app.persistence.models import Dataset, DatasetVersion
from settings import get_settings

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def test_migration_and_idempotent_registration() -> None:
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    name = f"test_{uuid.uuid4().hex[:12]}"
    path = ROOT / "use_cases/reservation/en/reservation_management_eval.yaml"
    engine = create_db_engine(get_settings())
    with Session(engine) as session:
        try:
            first = register(
                session,
                name=name,
                language="en",
                split="eval",
                version="1.0",
                checksum=file_checksum(path),
                example_count=1,
                entity_schema_version=3,
                report={"errors": 0},
            )
            again = register(
                session,
                name=name,
                language="en",
                split="eval",
                version="1.0",
                checksum=file_checksum(path),
                example_count=1,
                entity_schema_version=3,
                report={"errors": 0},
            )
            assert again.id == first.id and first.report == {"errors": 0}
        finally:
            session.rollback()
            ids = session.scalars(select(Dataset.id).filter_by(name=name)).all()
            session.execute(delete(DatasetVersion).where(DatasetVersion.dataset_id.in_(ids)))
            session.execute(delete(Dataset).where(Dataset.id.in_(ids)))
            session.commit()
        assert session.scalars(select(Dataset).filter_by(name=name)).all() == []
