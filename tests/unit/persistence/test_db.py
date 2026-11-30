from app.persistence.db import Base, create_db_engine
from settings import Settings


def test_base_metadata_has_naming_convention() -> None:
    assert Base.metadata.naming_convention["pk"] == "pk_%(table_name)s"


def test_engine_uses_psycopg3() -> None:
    engine = create_db_engine(Settings(_env_file=None))  # type: ignore[call-arg]
    assert engine.dialect.driver == "psycopg"
