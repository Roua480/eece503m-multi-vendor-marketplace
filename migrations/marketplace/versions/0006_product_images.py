"""Bounded product image storage, separate from product metadata.

Revision ID: 0006_product_images
Revises: 0005_checkout_lease_token
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_product_images"
down_revision = "0005_checkout_lease_token"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "product_images",
        sa.Column("product_id", sa.String(36), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.CheckConstraint("length(data) BETWEEN 1 AND 524288", name="product_image_size"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("product_id"),
    )


def downgrade():
    op.drop_table("product_images")
