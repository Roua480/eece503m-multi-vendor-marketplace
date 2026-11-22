"""Verified phone challenges and cross-account promotion identity."""

import sqlalchemy as sa
from alembic import op

revision = "0003_verified_phone"
down_revision = "0002_seed_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("verified_phone_key", sa.String(64), nullable=True))
    op.add_column("users", sa.Column("phone_verification_sid", sa.String(34), nullable=True))
    op.add_column(
        "users",
        sa.Column("phone_verification_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("users", sa.Column("phone_verification_version", sa.Integer(), nullable=True))
    with op.batch_alter_table("coupon_uses") as batch:
        batch.add_column(sa.Column("verified_phone_key", sa.String(64), nullable=True))
        batch.create_unique_constraint("coupon_once_per_phone", ["coupon_id", "verified_phone_key"])


def downgrade():
    with op.batch_alter_table("coupon_uses") as batch:
        batch.drop_constraint("coupon_once_per_phone", type_="unique")
        batch.drop_column("verified_phone_key")
    for name in (
        "phone_verification_version",
        "phone_verification_expires_at",
        "phone_verification_sid",
        "verified_phone_key",
    ):
        op.drop_column("users", name)
