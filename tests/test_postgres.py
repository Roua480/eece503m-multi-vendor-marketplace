"""Real PostgreSQL checks. These do not claim business concurrency coverage."""

import os

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from gateway import create_app as gateway_factory
from gateway.models import db as gateway_db
from marketplace import create_app
from marketplace.models import Product, User, db
from marketplace.seed import seed

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="module")
def pg_app():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url or not os.environ.get("TEST_GATEWAY_DATABASE_URL"):
        pytest.skip("Set TEST_DATABASE_URL and TEST_GATEWAY_DATABASE_URL for PostgreSQL checks")
    assert url.startswith("postgresql+psycopg://")
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "postgres-test-session-key-" * 3,
            "SQLALCHEMY_DATABASE_URI": url,
            "RATELIMIT_ENABLED": False,
        }
    )
    with app.app_context():
        seed()
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


def test_postgres_seed_and_session_login(pg_app):
    from tests.conftest import login

    client = pg_app.test_client()
    assert login(client)["roles"] == ["Buyer"]
    assert client.get("/api/products").status_code == 200
    with pg_app.app_context():
        seed()
        assert len(list(db.session.scalars(select(User)))) == 5


def test_postgres_schema_is_migrated_and_separate(pg_app):
    with pg_app.app_context():
        tables = set(inspect(db.engine).get_table_names())
        assert {
            "users",
            "products",
            "orders",
            "order_items",
            "coupons",
            "coupon_uses",
            "payments",
            "checkout_attempts",
            "alembic_version",
        } <= tables
        assert "charges" not in tables
    gateway = gateway_factory(
        {
            "SQLALCHEMY_DATABASE_URI": os.environ["TEST_GATEWAY_DATABASE_URL"],
            "GATEWAY_API_TOKEN": "token-" * 10,
            "PAYMENT_SIGNING_KEY": "signing-" * 10,
        }
    )
    with gateway.app_context():
        assert set(inspect(gateway_db.engine).get_table_names()) == {"charges", "alembic_version"}
        gateway_db.engine.dispose()


def test_postgres_stock_and_separation_constraints(pg_app):
    with pg_app.app_context():
        product = db.session.scalar(select(Product).where(Product.name == "Last Unit"))
        product.stock = -1
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        buyer = db.session.scalar(select(User).where(User.email == "buyer@demo.local"))
        buyer.is_admin = True
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
