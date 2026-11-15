"""Alembic marketplace environment; DATABASE_URL must be explicit."""

import os

from alembic import context
from sqlalchemy import create_engine, pool

from marketplace.models import db

target_metadata = db.metadata
url = os.environ["DATABASE_URL"]
if context.is_offline_mode():
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(url, poolclass=pool.NullPool).connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
