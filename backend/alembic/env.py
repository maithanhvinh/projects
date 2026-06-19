import os
from logging.config import fileConfig
from sqlalchemy import pool, engine_from_config
from alembic import context

# Import all models so metadata is populated
from app.database import Base
from app.models import device_mapping, sync_run, app_config  # noqa

config = context.config
fileConfig(config.config_file_name)
target_metadata = Base.metadata

# Override URL from environment (uses sync psycopg2 driver for migrations)
db_url = os.environ.get("ALEMBIC_DATABASE_URL") or config.get_main_option("sqlalchemy.url")
config.set_main_option("sqlalchemy.url", db_url)


def run_migrations_offline() -> None:
    context.configure(
        url=db_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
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
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
