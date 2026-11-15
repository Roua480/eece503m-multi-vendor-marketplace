"""Independent Alembic history and database for the payment simulator."""

import os

from alembic import context
from sqlalchemy import create_engine, pool

from gateway.models import db

target_metadata = db.metadata
url = os.environ["GATEWAY_DATABASE_URL"]
if context.is_offline_mode():
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(url, poolclass=pool.NullPool).connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
