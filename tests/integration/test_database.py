import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.persistence.db import create_db_engine
from settings import get_settings

pytestmark = pytest.mark.integration


def test_can_connect() -> None:
    engine = create_db_engine(get_settings())
    with engine.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar() == 1


def test_alembic_upgrade_head() -> None:
    command.upgrade(Config("alembic.ini"), "head")
