"""Separate gateway metadata and connection; no marketplace foreign keys."""

from datetime import datetime

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from shared.identifiers import new_id, utcnow


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)


class Charge(db.Model):
    __tablename__ = "charges"
    id: Mapped[str] = mapped_column(db.String(36), primary_key=True, default=new_id)
    idempotency_key: Mapped[str] = mapped_column(db.String(128), unique=True)
    request_hash: Mapped[str] = mapped_column(db.String(64))
    status: Mapped[str] = mapped_column(db.String(16))
    amount_cents: Mapped[int] = mapped_column(db.BigInteger)
    currency: Mapped[str] = mapped_column(db.String(3))
    created_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        CheckConstraint("status IN ('Approved', 'Declined')", name="charge_status"),
        CheckConstraint("amount_cents >= 0 AND currency = 'USD'", name="charge_amount"),
    )
