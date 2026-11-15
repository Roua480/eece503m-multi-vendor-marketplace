import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from marketplace.models import Coupon, Product, User, db


@pytest.mark.parametrize("price,stock", [(-1, 1), (100, -1)])
def test_database_rejects_negative_stock_or_price(app, price, stock):
    with app.app_context():
        seller = db.session.scalar(select(User).where(User.is_seller.is_(True)))
        db.session.add(
            Product(
                seller_id=seller.id,
                name="invalid",
                description="invalid",
                price_cents=price,
                stock=stock,
                status="Draft",
            )
        )
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


@pytest.mark.parametrize(
    "changes",
    [
        {"is_admin": True},
        {"is_finance": True},
        {"is_buyer": False, "is_seller": True},
        {"seller_verified": True},
    ],
)
def test_database_enforces_role_constraints(app, demo_hash, changes):
    with app.app_context():
        values = dict(
            full_name="Invalid",
            email=f"{uuid.uuid4()}@demo.local",
            phone="123",
            password_hash=demo_hash,
            is_buyer=True,
            is_seller=False,
            is_admin=False,
            is_finance=False,
            seller_verified=False,
        )
        values.update(changes)
        db.session.add(User(**values))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_coupon_usage_cap_is_a_database_constraint(app):
    with app.app_context():
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == "LASTUSE"))
        coupon.uses_count = 2
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
