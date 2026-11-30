"""Alembic environment. The database URL always comes from application settings.

The URL is never routed through `config.set_main_option`: configparser treats `%` as
interpolation, which breaks passwords containing it.
"""

from logging.config import fileConfig

from alembic import context

from app.persistence import models  # noqa: F401  (registers the tables on Base)
from app.persistence.db import Base, create_db_engine
from settings import get_settings

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=get_settings().database_url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_db_engine(get_settings())
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
