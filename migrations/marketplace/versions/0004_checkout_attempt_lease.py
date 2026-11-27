"""Checkout attempt creator lease and retirement (T12/T40).

Revision ID: 0004_checkout_attempt_lease
Revises: 0003_verified_phone
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_checkout_attempt_lease"
down_revision = "0003_verified_phone"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "checkout_attempts",
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "checkout_attempts",
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_column("checkout_attempts", "retired_at")
    op.drop_column("checkout_attempts", "lease_expires_at")
