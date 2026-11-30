"""Against the real Postgres (`docker compose up -d postgres`)."""

from pathlib import Path

import pytest
import yaml
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from app.datasets.registry import file_checksum, register
from app.persistence.db import create_db_engine
from settings import get_settings

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def test_migration_and_idempotent_registration() -> None:
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    path = ROOT / "use_cases/en/reservation_management_eval.yaml"
    dataset = yaml.safe_load(path.read_text())["dataset"]
    engine = create_db_engine(get_settings())
    with Session(engine) as session:
        args = dict(
            name="reservation_management",
            language="en",
            split="eval",
            version=str(dataset["version"]),
            checksum=file_checksum(path),
            example_count=len(dataset["examples"]),
            entity_schema_version=dataset["entity_schema"]["version"],
            report={"errors": 0},
        )
        first = register(session, **args)
        again = register(session, **args)
        assert again.id == first.id and first.report == {"errors": 0}
