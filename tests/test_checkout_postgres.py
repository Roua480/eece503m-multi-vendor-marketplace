"""PostgreSQL concurrency evidence for the checkout coordinator (A13/A14/A15).

Real threads, real HTTP requests, independent PostgreSQL connections and a barrier.
Inventory and gateway ports are the contract fakes in tests/checkout_fakes.py (they
take FOR UPDATE row locks as the contract requires); the coupon ports are Mhamad's real
marketplace.services.coupons module. Re-run these with the remaining owners' real
modules once merged; that run is the final acceptance evidence.
"""

import os
import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select
from werkzeug.security import generate_password_hash

from marketplace import create_app
from marketplace.models import (
    CheckoutAttempt,
    Coupon,
    CouponUse,
    Order,
    OrderItem,
    Payment,
    Product,
    User,
    db,
)
from tests import checkout_fakes
from tests.checkout_fakes import FakeGateway

pytestmark = pytest.mark.postgres
PASSWORD = "TestOnly-Checkout!2026"


@pytest.fixture
def world():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated migrated PostgreSQL test database")
    assert url.startswith("postgresql+psycopg://")
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "checkout-postgres-test-key-" * 3,
            "SQLALCHEMY_DATABASE_URI": url,
            "RATELIMIT_ENABLED": False,
        }
    )
    gateway = FakeGateway(delay=0.3)  # Hold row locks long enough for the rival to queue.
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    password_hash = generate_password_hash(PASSWORD)
    ids = {"users": [], "products": [], "coupons": []}

    def user(**roles):
        account = User(
            full_name="Checkout Test",
            email=f"{uuid.uuid4()}@example.test",
            phone="123",
            password_hash=password_hash,
            **roles,
        )
        db.session.add(account)
        db.session.flush()
        ids["users"].append(account.id)
        return account

    with app.app_context():
        seller = user(is_seller=True, seller_verified=True, store_name="Race Store")
        finance = user(is_buyer=False, is_finance=True)
        buyers = [user() for _ in range(2)]
        products = []
        for stock in (1, 50, 50):
            product = Product(
                seller_id=seller.id,
                name=f"Race {uuid.uuid4()}",
                description="Concurrency fixture",
                price_cents=1000,
                stock=stock,
                status="Published",
            )
            db.session.add(product)
            db.session.flush()
            products.append(product.id)
        ids["products"] = products
        now = datetime.now(UTC)
        coupon = Coupon(
            code=f"RACE{uuid.uuid4().hex[:12].upper()}",
            type="fixed",
            value=100,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=1),
            max_uses=1,
            created_by=finance.id,
        )
        per_buyer = Coupon(
            code=f"ONCE{uuid.uuid4().hex[:12].upper()}",
            type="percentage",
            value=10,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=1),
            max_uses=10,
            created_by=finance.id,
        )
        db.session.add_all([coupon, per_buyer])
        db.session.commit()
        ids["coupons"] = [coupon.id, per_buyer.id]
        state = {
            "app": app,
            "gateway": gateway,
            "buyers": [b.email for b in buyers],
            "last_unit": products[0],
            "plenty": products[1:],
            "coupon": coupon.code,
            "per_buyer_coupon": per_buyer.code,
        }
    try:
        yield state
    finally:
        with app.app_context():
            db.session.rollback()
            users = ids["users"]
            orders = select(Order.id).where(Order.buyer_id.in_(users))
            db.session.execute(delete(CouponUse).where(CouponUse.buyer_id.in_(users)))
            db.session.execute(delete(CheckoutAttempt).where(CheckoutAttempt.buyer_id.in_(users)))
            db.session.execute(delete(Payment).where(Payment.order_id.in_(orders)))
            db.session.execute(delete(OrderItem).where(OrderItem.order_id.in_(orders)))
            db.session.execute(delete(Order).where(Order.buyer_id.in_(users)))
            db.session.execute(delete(Coupon).where(Coupon.id.in_(ids["coupons"])))
            db.session.execute(delete(Product).where(Product.id.in_(ids["products"])))
            db.session.execute(delete(User).where(User.id.in_(users)))
            db.session.commit()
            db.session.remove()
            db.engine.dispose()


def _client(app, email):
    client = app.test_client()
    token = client.get("/api/auth/csrf").json["csrf_token"]
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
        headers={"X-CSRFToken": token},
    )
    assert response.status_code == 200, response.json
    return client, client.get("/api/auth/csrf").json["csrf_token"]


def _race(app, attempts):
    """attempts: list of (email, payload). Start every POST at the same instant."""
    prepared = [(*_client(app, email), payload) for email, payload in attempts]
    barrier = threading.Barrier(len(prepared))
    results = [None] * len(prepared)

    def run(index, client, token, payload):
        barrier.wait()
        response = client.post("/api/checkout", json=payload, headers={"X-CSRFToken": token})
        results[index] = (response.status_code, response.json)

    threads = [
        threading.Thread(target=run, args=(i, client, token, payload))
        for i, (client, token, payload) in enumerate(prepared)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert all(result is not None for result in results), "a checkout thread did not finish"
    return results


def _payload(product_id, key=None, **extra):
    return {
        "items": [{"product_id": product_id, "quantity": 1}],
        "shipping_address": "Race Street, Beirut",
        "test_card_label": "TEST-APPROVE",
        "idempotency_key": key or f"race-{uuid.uuid4()}",
        **extra,
    }


def test_two_buyers_racing_for_the_last_unit_produce_one_paid_order(world):
    app, gateway = world["app"], world["gateway"]
    results = _race(app, [(email, _payload(world["last_unit"])) for email in world["buyers"]])
    statuses = sorted(status for status, _ in results)
    assert statuses == [201, 409], results
    with app.app_context():
        assert db.session.get(Product, world["last_unit"]).stock == 0
        paid = db.session.scalar(
            select(func.count())
            .select_from(OrderItem)
            .join(Order, Order.id == OrderItem.order_id)
            .where(OrderItem.product_id == world["last_unit"], Order.status == "Paid")
        )
        assert paid == 1
    assert gateway.calls == 1  # The loser was rejected before any charge.


def test_concurrent_retries_with_one_key_create_one_order_and_one_charge(world):
    app, gateway = world["app"], world["gateway"]
    payload = _payload(world["plenty"][0], key=f"same-{uuid.uuid4()}")
    email = world["buyers"][0]
    results = _race(app, [(email, payload), (email, payload)])
    assert sorted(status for status, _ in results) == [200, 201], results
    assert len({body["order"]["id"] for _, body in results}) == 1
    assert sorted(body["replayed"] for _, body in results) == [False, True]
    assert gateway.calls == 1
    with app.app_context():
        assert db.session.get(Product, world["plenty"][0]).stock == 49


def test_two_buyers_racing_for_the_last_coupon_use_redeem_it_once(world):
    app, gateway = world["app"], world["gateway"]
    # Different products, so only the coupon row lock serializes the two checkouts.
    attempts = [
        (email, _payload(product, coupon_code=world["coupon"]))
        for email, product in zip(world["buyers"], world["plenty"], strict=True)
    ]
    results = _race(app, attempts)
    assert sorted(status for status, _ in results) == [201, 409], results
    with app.app_context():
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == world["coupon"]))
        assert coupon.uses_count == 1
        uses = db.session.scalar(
            select(func.count()).select_from(CouponUse).where(CouponUse.coupon_id == coupon.id)
        )
        assert uses == 1
    assert gateway.calls == 1


def test_one_buyer_two_keys_cannot_use_a_coupon_twice_concurrently(world):
    app, gateway = world["app"], world["gateway"]
    email = world["buyers"][0]
    code = world["per_buyer_coupon"]  # Plenty of global uses; only once-per-buyer applies.
    attempts = [(email, _payload(product, coupon_code=code)) for product in world["plenty"]]
    results = _race(app, attempts)
    assert sorted(status for status, _ in results) == [201, 409], results
    with app.app_context():
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == code))
        assert coupon.uses_count == 1
        uses = db.session.scalar(
            select(func.count()).select_from(CouponUse).where(CouponUse.coupon_id == coupon.id)
        )
        assert uses == 1
    assert gateway.calls == 1
