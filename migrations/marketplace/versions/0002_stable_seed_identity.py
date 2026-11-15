"""Preserve seeded Admin identity after changing the default email.

Revision ID: 0002_seed_identity
Revises: 0001_marketplace
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_seed_identity"
down_revision = "0001_marketplace"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("seed_key", sa.String(length=32), nullable=True))
    op.create_index("ix_users_seed_key", "users", ["seed_key"], unique=True)


def downgrade():
    op.drop_index("ix_users_seed_key", table_name="users")
    op.drop_column("users", "seed_key")
