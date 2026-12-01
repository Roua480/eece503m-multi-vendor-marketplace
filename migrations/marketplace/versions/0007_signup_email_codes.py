"""Persist short-lived signup email challenges."""

import sqlalchemy as sa
from alembic import op

revision = "0007_signup_email_codes"
down_revision = "0006_product_images"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "signup_codes",
        sa.Column("email_key", sa.String(64), primary_key=True),
        sa.Column("nonce_digest", sa.String(64), nullable=False),
        sa.Column("code_digest", sa.String(64), nullable=False),
        sa.Column("issued_at", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )
    op.create_index("ix_signup_codes_issued_at", "signup_codes", ["issued_at"])


def downgrade():
    op.drop_table("signup_codes")
