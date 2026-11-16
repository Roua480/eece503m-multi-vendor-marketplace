"""Real READ COMMITTED policy rechecks, not a claim of completed checkout concurrency."""

import os
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.security import generate_password_hash

from marketplace import create_app
from marketplace.models import Order, User, db
from marketplace.policy import authorize

pytestmark = pytest.mark.postgres


@pytest.fixture
def pg_policy_resources():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated migrated PostgreSQL test database")
    assert url.startswith("postgresql+psycopg://")
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "section2-postgres-key-" * 3,
            "SQLALCHEMY_DATABASE_URI": url,
            "RATELIMIT_ENABLED": False,
        }
    )
    with app.app_context():
        password_hash = generate_password_hash("TestOnly-Section2!")
        buyer = User(
            full_name="Policy Buyer",
            email=f"{uuid.uuid4()}@example.test",
            phone="123",
            password_hash=password_hash,
        )
        seller = User(
            full_name="Policy Seller",
            email=f"{uuid.uuid4()}@example.test",
            phone="123",
            password_hash=password_hash,
            is_seller=True,
            seller_verified=True,
        )
        db.session.add_all([buyer, seller])
        db.session.flush()
        order = Order(
            buyer_id=buyer.id,
            seller_id=seller.id,
            status="Paid",
            shipping_address="Not logged",
            subtotal_cents=100,
            discount_cents=0,
            total_cents=100,
        )
        db.session.add(order)
        db.session.commit()
        ids = (buyer.id, seller.id, order.id)
    try:
        yield app, ids
    finally:
        with app.app_context():
            db.session.rollback()
            order = db.session.get(Order, ids[2])
            if order:
                db.session.delete(order)
                db.session.flush()
            for user_id in ids[:2]:
                user = db.session.get(User, user_id)
                if user:
                    db.session.delete(user)
            db.session.commit()
            db.engine.dispose()


def test_postgres_locked_refresh_rejects_a_concurrently_changed_state(pg_policy_resources):
    app, (_, seller_id, order_id) = pg_policy_resources
    with app.app_context():
        session = db.session()
        user = session.get(User, seller_id)
        order = session.get(Order, order_id)
        assert authorize(user, "order.ship", {"resource": order})
        with Session(db.engine) as writer:
            changed = writer.get(Order, order_id)
            changed.status = "Shipped"
            changed.tracking_number = "OTHER-TRANSACTION"
            writer.commit()
        # Refresh the same cached object while taking the row lock.
        refreshed = session.scalar(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        assert refreshed is order and refreshed.status == "Shipped"
        assert not authorize(user, "order.ship", {"resource": refreshed})
        assert session.in_transaction()
        session.rollback()


def test_postgres_refreshed_actor_suspension_overrides_existing_permission(pg_policy_resources):
    app, (_, seller_id, order_id) = pg_policy_resources
    with app.app_context():
        session = db.session()
        user = session.get(User, seller_id)
        order = session.get(Order, order_id)
        assert authorize(user, "order.ship", {"resource": order})
        with Session(db.engine) as writer:
            writer.get(User, seller_id).suspended = True
            writer.commit()
        refreshed_user = session.scalar(
            select(User).where(User.id == seller_id).execution_options(populate_existing=True)
        )
        decision = authorize(refreshed_user, "order.ship", {"resource": order})
        assert not decision and decision.reason == "suspended"
        assert session.in_transaction()
        session.rollback()
