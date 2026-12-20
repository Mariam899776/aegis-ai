"""Alembic environment.

The database URL comes from the caller or from application settings, never from
alembic.ini, so a committed file cannot leak a credential. A caller that sets the URL
on the Alembic config - the test harness does - wins over the settings, because the
settings are cached: a run that migrated "the application's database" while the tests
were pointed elsewhere would migrate the wrong one and say nothing. Autogenerate
compares the ORM metadata in ``app.db.base`` against the live database.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import Settings
from app.db import models  # noqa: F401  (imports register all models on Base.metadata)
from app.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

if not config.get_main_option("sqlalchemy.url", None):
    # Settings() rather than get_settings(): the cache may hold a configuration loaded
    # before this process was pointed at a database.
    config.set_main_option("sqlalchemy.url", Settings().db.url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
