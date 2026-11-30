from logging.config import fileConfig
import os
import sys
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# Make Alembic invocation independent of the caller's current working directory.
cloud_root = str(Path(__file__).resolve().parents[1])
if cloud_root not in sys.path:
    sys.path.insert(0, cloud_root)

from app.database import Base
from app import models  # noqa: F401

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
config.set_main_option("sqlalchemy.url", os.environ["KAANIX_CLOUD_DATABASE_URL"])
target_metadata = Base.metadata

# These indexes are deliberately owned by historical migrations rather than
# current ORM metadata.  In particular, 0001 creates current metadata before
# 0002 adds three operational indexes, so adding them to Base.metadata would
# break a fresh upgrade by attempting to create them twice.  Ignore only these
# exact reflected-only indexes; every other schema difference remains visible.
MIGRATION_OWNED_INDEXES = frozenset({
    "ux_branches_company_code",
    "ix_received_events_device_sequence",
    "ix_received_events_received_id",
    "ix_stock_movements_product_occurred",
})

def include_object(_object, name, type_, reflected, compare_to):
    return not (type_ == "index" and reflected and compare_to is None
                and name in MIGRATION_OWNED_INDEXES)

def run_migrations_offline():
    context.configure(url=config.get_main_option("sqlalchemy.url"), target_metadata=target_metadata,
                      literal_binds=True, dialect_opts={"paramstyle": "named"},
                      include_object=include_object)
    with context.begin_transaction(): context.run_migrations()

def run_migrations_online():
    connectable = engine_from_config(config.get_section(config.config_ini_section), prefix="sqlalchemy.",
                                     poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          include_object=include_object)
        with context.begin_transaction(): context.run_migrations()

run_migrations_offline() if context.is_offline_mode() else run_migrations_online()
