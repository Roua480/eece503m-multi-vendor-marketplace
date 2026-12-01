"""Initial shared schema. Changes require a migration and contract update."""

from datetime import datetime

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from shared.identifiers import new_id, utcnow


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)


class SignupCode(db.Model):
    __tablename__ = "signup_codes"

    email_key: Mapped[str] = mapped_column(db.String(64), primary_key=True)
    nonce_digest: Mapped[str] = mapped_column(db.String(64))
    code_digest: Mapped[str] = mapped_column(db.String(64))
    issued_at: Mapped[int] = mapped_column(index=True)
    attempts: Mapped[int]


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(db.String(36), primary_key=True, default=new_id)
    full_name: Mapped[str] = mapped_column(db.String(120))
    email: Mapped[str] = mapped_column(db.String(254), unique=True)
    phone: Mapped[str] = mapped_column(db.String(32))
    verified_phone_key: Mapped[str | None] = mapped_column(db.String(64))
    phone_verification_sid: Mapped[str | None] = mapped_column(db.String(34))
    phone_verification_expires_at: Mapped[datetime | None] = mapped_column(
        db.DateTime(timezone=True)
    )
    phone_verification_version: Mapped[int | None] = mapped_column(db.Integer)
    password_hash: Mapped[str] = mapped_column(db.String(255))
    # Stable fixture identity survives the mandatory default-admin email change.
    seed_key: Mapped[str | None] = mapped_column(db.String(32), unique=True, index=True)
    is_buyer: Mapped[bool] = mapped_column(default=True)
    is_seller: Mapped[bool] = mapped_column(default=False)
    is_finance: Mapped[bool] = mapped_column(default=False)
    is_admin: Mapped[bool] = mapped_column(default=False)
    suspended: Mapped[bool] = mapped_column(default=False)
    must_reset_credentials: Mapped[bool] = mapped_column(default=False)
    session_version: Mapped[int] = mapped_column(default=1)
    store_name: Mapped[str | None] = mapped_column(db.String(120))
    seller_verified: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        CheckConstraint("NOT (is_seller AND NOT is_buyer)", name="seller_keeps_buyer"),
        CheckConstraint(
            "NOT ((is_admin OR is_finance) AND (is_buyer OR is_seller))", name="staff_separation"
        ),
        CheckConstraint("NOT (is_admin AND is_finance)", name="distinct_staff_roles"),
        CheckConstraint("is_buyer OR is_seller OR is_admin OR is_finance", name="has_role"),
        CheckConstraint("NOT seller_verified OR is_seller", name="verification_requires_seller"),
        CheckConstraint("session_version >= 1", name="positive_session_version"),
        CheckConstraint("email = lower(email)", name="normalized_email"),
    )

    @property
    def roles(self):
        return frozenset(
            role
            for role, enabled in (
                ("Buyer", self.is_buyer),
                ("Seller", self.is_seller),
                ("FinanceOfficer", self.is_finance),
                ("Admin", self.is_admin),
            )
            if enabled
        )

    @property
    def is_active(self):
        return not self.suspended


class Product(db.Model):
    __tablename__ = "products"
    id: Mapped[str] = mapped_column(db.String(36), primary_key=True, default=new_id)
    seller_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(db.String(160))
    description: Mapped[str] = mapped_column(db.Text)
    price_cents: Mapped[int] = mapped_column(db.BigInteger)
    stock: Mapped[int] = mapped_column(db.Integer)
    status: Mapped[str] = mapped_column(db.String(16), default="Draft")
    image: Mapped["ProductImage | None"] = relationship(
        lazy="selectin", uselist=False, cascade="all, delete-orphan"
    )
    __table_args__ = (
        CheckConstraint("price_cents >= 0", name="product_nonnegative_price"),
        CheckConstraint("stock >= 0", name="product_nonnegative_stock"),
        CheckConstraint("status IN ('Draft', 'Published')", name="product_status"),
    )


class ProductImage(db.Model):
    """One bounded, re-encoded JPEG per product; never an uploaded filename/path."""

    __tablename__ = "product_images"
    product_id: Mapped[str] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    # Catalog queries load presence only, not the image bytes.
    data: Mapped[bytes] = mapped_column(db.LargeBinary, deferred=True)
    __table_args__ = (
        CheckConstraint("length(data) BETWEEN 1 AND 524288", name="product_image_size"),
    )


class Coupon(db.Model):
    __tablename__ = "coupons"
    id: Mapped[str] = mapped_column(db.String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(db.String(40), unique=True)
    type: Mapped[str] = mapped_column(db.String(16))
    value: Mapped[int] = mapped_column(db.BigInteger)
    valid_from: Mapped[datetime] = mapped_column(db.DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(db.DateTime(timezone=True))
    max_uses: Mapped[int] = mapped_column(db.Integer)
    uses_count: Mapped[int] = mapped_column(db.Integer, default=0)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        CheckConstraint("type IN ('percentage', 'fixed')", name="coupon_type"),
        CheckConstraint(
            "value > 0 AND (type != 'percentage' OR value <= 100)", name="coupon_value"
        ),
        CheckConstraint("valid_until > valid_from", name="coupon_date_range"),
        CheckConstraint(
            "max_uses > 0 AND uses_count >= 0 AND uses_count <= max_uses",
            name="coupon_usage_bounds",
        ),
    )


class Order(db.Model):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(db.String(36), primary_key=True, default=new_id)
    buyer_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    seller_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(db.String(16))
    shipping_address: Mapped[str] = mapped_column(db.String(1000))
    subtotal_cents: Mapped[int] = mapped_column(db.BigInteger)
    discount_cents: Mapped[int] = mapped_column(db.BigInteger)
    total_cents: Mapped[int] = mapped_column(db.BigInteger)
    currency: Mapped[str] = mapped_column(db.String(3), default="USD")
    coupon_id: Mapped[str | None] = mapped_column(ForeignKey("coupons.id"))
    tracking_number: Mapped[str | None] = mapped_column(db.String(120))
    created_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        CheckConstraint(
            "status IN ('Paid', 'Failed', 'Shipped', 'Delivered')", name="order_status"
        ),
        CheckConstraint("buyer_id != seller_id", name="no_self_purchase"),
        CheckConstraint(
            "subtotal_cents >= 0 AND discount_cents >= 0 AND discount_cents <= subtotal_cents AND total_cents = subtotal_cents - discount_cents",
            name="order_amounts",
        ),
        CheckConstraint("currency = 'USD'", name="order_usd"),
        CheckConstraint(
            "status NOT IN ('Shipped', 'Delivered') OR (tracking_number IS NOT NULL AND length(trim(tracking_number)) > 0)",
            name="shipment_requires_tracking",
        ),
    )


class OrderItem(db.Model):
    __tablename__ = "order_items"
    id: Mapped[str] = mapped_column(db.String(36), primary_key=True, default=new_id)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"))
    name: Mapped[str] = mapped_column(db.String(160))
    quantity: Mapped[int] = mapped_column(db.Integer)
    unit_price_cents: Mapped[int] = mapped_column(db.BigInteger)
    __table_args__ = (
        UniqueConstraint("order_id", "product_id", name="one_line_per_product"),
        CheckConstraint("quantity > 0 AND unit_price_cents >= 0", name="valid_order_item"),
    )


class CouponUse(db.Model):
    __tablename__ = "coupon_uses"
    id: Mapped[str] = mapped_column(db.String(36), primary_key=True, default=new_id)
    coupon_id: Mapped[str] = mapped_column(ForeignKey("coupons.id"))
    buyer_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), unique=True)
    verified_phone_key: Mapped[str | None] = mapped_column(db.String(64))
    __table_args__ = (
        UniqueConstraint("coupon_id", "buyer_id", name="coupon_once_per_buyer"),
        UniqueConstraint("coupon_id", "verified_phone_key", name="coupon_once_per_phone"),
    )


class Payment(db.Model):
    __tablename__ = "payments"
    id: Mapped[str] = mapped_column(db.String(36), primary_key=True, default=new_id)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), unique=True)
    charge_id: Mapped[str] = mapped_column(db.String(36), unique=True)
    status: Mapped[str] = mapped_column(db.String(16))
    amount_cents: Mapped[int] = mapped_column(db.BigInteger)
    currency: Mapped[str] = mapped_column(db.String(3), default="USD")
    created_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        CheckConstraint("status IN ('Approved', 'Declined')", name="payment_status"),
        CheckConstraint("amount_cents >= 0 AND currency = 'USD'", name="payment_amount"),
    )


class CheckoutAttempt(db.Model):
    __tablename__ = "checkout_attempts"
    id: Mapped[str] = mapped_column(db.String(36), primary_key=True, default=new_id)
    buyer_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[str] = mapped_column(db.String(128))
    request_hash: Mapped[str] = mapped_column(db.String(64))
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)
    # Creator lease (T12/T40): while the creator's token is in place only the creating
    # request may act on the attempt. A duplicate may take over (clearing the token, in its
    # own commit) only after lease_expires_at, so the creator can tell, without any clock.
    lease_token: Mapped[str | None] = mapped_column(db.String(32))
    lease_expires_at: Mapped[datetime | None] = mapped_column(db.DateTime(timezone=True))
    # Set when the creator stopped before any payment: this key can never be charged.
    retired_at: Mapped[datetime | None] = mapped_column(db.DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("buyer_id", "idempotency_key", name="checkout_idempotency"),)
