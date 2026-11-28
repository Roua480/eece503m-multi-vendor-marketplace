"""Checkout attempt fencing token (T12/T40, independent review of 0004).

Revision ID: 0005_checkout_lease_token
Revises: 0004_checkout_attempt_lease

The creator's retirement decision no longer depends on clocks: only the request whose
token is still on the row may retire the attempt, and a takeover clears the token in its
own commit before any charge. Existing rows get NULL. A NULL token with a still-valid
lease is treated as held until the lease expires, so a creator still running 0004-era
code during the upgrade cannot be raced; otherwise NULL rows stay resumable as before.

Deployment: stop every pre-0005 checkout worker before upgrading, and never run old and
new workers together. The rule above covers an old creator, but an old DUPLICATE would
resume an expired attempt without committing a takeover. Preserve retired_at tombstones.

Downgrade warning: downgrading below 0004 drops retired_at, which makes retired keys
resumable again. Downgrade only an empty or test database.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_checkout_lease_token"
down_revision = "0004_checkout_attempt_lease"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("checkout_attempts", sa.Column("lease_token", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("checkout_attempts", "lease_token")
