"""PostgreSQL concurrency evidence for the checkout coordinator (A13/A14/A15).

Real threads, real HTTP requests, independent PostgreSQL connections and a barrier.
Inventory and coupon ports use the production modules. The gateway remains the
test-only FakeGateway in tests/checkout_fakes.py. Re-run with the real gateway
client and persisted gateway once merged; this is not full end-to-end evidence.
"""

import dataclasses
import os
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select, text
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
from marketplace.services.errors import ConflictError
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


def test_concurrent_retries_of_a_charged_but_rolled_back_checkout_create_one_order(world):
    """T12/T40: after a post-charge rollback, two simultaneous unchanged retries resume the
    durable binding; the attempt-row lock serializes them, giving one order and one charge."""
    app, gateway = world["app"], world["gateway"]
    email, product = world["buyers"][0], world["plenty"][0]
    payload = _payload(product, key=f"recover-{uuid.uuid4()}")
    original_ports = app.extensions["checkout_ports"]

    def fail_after_charge(*args):
        raise ConflictError("Simulated failure after the gateway charged.")

    app.extensions["checkout_ports"] = dataclasses.replace(
        original_ports, decrement_stock=fail_after_charge
    )
    client, token = _client(app, email)
    first = client.post("/api/checkout", json=payload, headers={"X-CSRFToken": token})
    assert first.status_code == 409, first.json
    assert first.json["error"]["details"]["payment_attempted"] is True
    app.extensions["checkout_ports"] = original_ports
    results = _race(app, [(email, payload), (email, payload)])
    assert sorted(status for status, _ in results) == [200, 201], results
    assert len({body["order"]["id"] for _, body in results}) == 1
    assert len(gateway.charges) == 1  # Every call reused the one stored charge.
    with app.app_context():
        assert db.session.get(Product, product).stock == 49
        order_id = results[0][1]["order"]["id"]
        payments = db.session.scalar(
            select(func.count()).select_from(Payment).where(Payment.order_id == order_id)
        )
        assert payments == 1


def test_modified_retry_after_a_rolled_back_charge_is_refused_on_postgres(world):
    """Nour's review scenario on real PostgreSQL: same key and amount, different address."""
    app, gateway = world["app"], world["gateway"]
    email, product = world["buyers"][0], world["plenty"][0]
    payload = _payload(product, key=f"modified-{uuid.uuid4()}")
    original_ports = app.extensions["checkout_ports"]

    def fail_after_charge(*args):
        raise ConflictError("Simulated failure after the gateway charged.")

    app.extensions["checkout_ports"] = dataclasses.replace(
        original_ports, decrement_stock=fail_after_charge
    )
    client, token = _client(app, email)
    assert (
        client.post("/api/checkout", json=payload, headers={"X-CSRFToken": token}).status_code
        == 409
    )
    app.extensions["checkout_ports"] = original_ports
    calls = gateway.calls
    modified = dict(payload, shipping_address="Another street, Beirut")
    token = client.get("/api/auth/csrf").json["csrf_token"]
    response = client.post("/api/checkout", json=modified, headers={"X-CSRFToken": token})
    assert response.status_code == 409
    assert response.json["error"]["details"]["payment_attempted"] is True
    assert gateway.calls == calls and len(gateway.charges) == 1
    with app.app_context():
        assert db.session.get(Product, product).stock == 50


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


@pytest.mark.parametrize("event", ["version_revoked", "absolute_expiry"])
def test_session_changes_while_checkout_waits_on_postgres_locks_block_payment(
    world, monkeypatch, event
):
    from marketplace import auth
    from marketplace.services import checkout as service

    app, gateway = world["app"], world["gateway"]
    client, token = _client(app, world["buyers"][0])
    with client.session_transaction() as browser_session:
        expires = browser_session["authenticated_at"] + app.config["AUTH_SESSION_MAX_AGE_SECONDS"]
    with app.app_context():
        engine = db.engine
        buyer_id = db.session.scalar(select(User.id).where(User.email == world["buyers"][0]))
    entered = threading.Event()
    original = service._lock_actor

    def lock_actor(session, actor_id):
        if event == "version_revoked":
            entered.set()
        actor = original(session, actor_id)
        if event == "absolute_expiry":
            entered.set()
        return actor

    monkeypatch.setattr(service, "_lock_actor", lock_actor)
    results, failures = [], []

    def run():
        try:
            response = client.post(
                "/api/checkout", json=_payload(world["plenty"][0]), headers={"X-CSRFToken": token}
            )
            results.append((response.status_code, response.json))
        except BaseException as exc:
            failures.append(exc)

    with engine.connect() as locker:
        transaction = locker.begin()
        if event == "version_revoked":
            locker.execute(
                User.__table__.update()
                .where(User.id == buyer_id)
                .values(session_version=User.session_version + 1)
            )
        else:
            locker.execute(
                select(Product.id).where(Product.id == world["plenty"][0]).with_for_update()
            )
        thread = threading.Thread(target=run)
        thread.start()
        try:
            assert entered.wait(10), "checkout did not reach its Buyer lock"
            deadline, waited = time.monotonic() + 10, False
            with engine.connect() as observer:
                while time.monotonic() < deadline:
                    waited = bool(
                        observer.scalar(
                            text(
                                "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid <> pg_backend_pid() AND wait_event_type='Lock'"
                            )
                        )
                    )
                    observer.rollback()
                    if waited:
                        break
                    time.sleep(0.01)
            assert waited, "checkout did not overlap the revocation/product lock"
            if event == "absolute_expiry":
                monkeypatch.setattr(auth, "session_now", lambda: expires)
        finally:
            transaction.commit()
            thread.join(timeout=20)
    assert not failures, failures
    assert not thread.is_alive()
    assert len(results) == 1 and results[0][0] == 403, results
    assert results[0][1]["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0
    with app.app_context():
        assert (
            db.session.scalar(
                select(func.count()).select_from(Order).where(Order.buyer_id == buyer_id)
            )
            == 0
        )
        assert (
            db.session.scalar(
                select(func.count())
                .select_from(CheckoutAttempt)
                .where(CheckoutAttempt.buyer_id == buyer_id)
            )
            == 1  # The binding is kept even before payment (review M1).
        )
        assert db.session.get(Product, world["plenty"][0]).stock == 50


def _wait_for_lock_waiter(engine, timeout=10):
    """True once any other backend in this database waits on a lock."""
    return _wait_for_waiter(engine, "", timeout)


def _wait_for_attempt_lock_waiter(engine, timeout=10):
    """True once a backend waits on the checkout attempt row itself (review, Low)."""
    return _wait_for_waiter(
        engine, " AND query ILIKE '%FROM checkout_attempts%FOR UPDATE%'", timeout
    )


def _wait_for_user_row_waiter(engine, timeout=10):
    """True once a backend waits on a users-row lock (FOR SHARE or FOR UPDATE)."""
    return _wait_for_waiter(engine, " AND query ILIKE '%FROM users%FOR %'", timeout)


def _wait_for_waiter(engine, extra, timeout):
    deadline = time.monotonic() + timeout
    with engine.connect() as observer:
        while time.monotonic() < deadline:
            waiting = observer.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()"
                    " AND pid <> pg_backend_pid() AND wait_event_type='Lock'" + extra
                )
            )
            observer.rollback()
            if waiting:
                return True
            time.sleep(0.01)
    return False


def test_duplicate_waiting_on_the_creator_never_charges_a_key_reported_unpaid(world, monkeypatch):
    """Nour's November 27 finding on real PostgreSQL. The creator holds the attempt lock;
    a same-key duplicate queues on it. The creator then stops before payment. Only after
    it has RETIRED the key does it answer payment_attempted=false, and the duplicate is
    refused with checkout_retired instead of resuming and charging behind its back."""
    from marketplace.services import checkout as service

    app, gateway = world["app"], world["gateway"]
    email, product = world["buyers"][0], world["plenty"][0]
    payload = _payload(product, key=f"lease-{uuid.uuid4()}")
    creator_client, creator_token = _client(app, email)
    peer_client, peer_token = _client(app, email)
    with app.app_context():
        engine = db.engine
        buyer_id = db.session.scalar(select(User.id).where(User.email == email))
    entered, release = threading.Event(), threading.Event()
    original = service._lock_actor
    results, failures = {}, []

    def lock_actor(session, actor_id):
        if threading.current_thread().name == "creator":
            entered.set()  # The creator now holds the attempt row lock.
            assert release.wait(20)
            raise ConflictError("Simulated stop before payment.")
        return original(session, actor_id)

    monkeypatch.setattr(service, "_lock_actor", lock_actor)

    def run(name, client, token):
        try:
            response = client.post("/api/checkout", json=payload, headers={"X-CSRFToken": token})
            results[name] = (response.status_code, response.json)
        except BaseException as exc:
            failures.append(exc)

    creator = threading.Thread(
        target=run, args=("creator", creator_client, creator_token), name="creator"
    )
    peer = threading.Thread(target=run, args=("peer", peer_client, peer_token), name="peer")
    creator.start()
    try:
        assert entered.wait(10), "the creator did not reach its locked phase"
        peer.start()
        assert _wait_for_attempt_lock_waiter(engine), "the duplicate did not queue on the attempt"
    finally:
        release.set()
        creator.join(timeout=30)
        if peer.ident is not None:  # Started.
            peer.join(timeout=30)
    assert not failures, failures
    assert results["creator"][0] == 409, results
    assert results["creator"][1]["error"]["details"]["payment_attempted"] is False
    assert results["peer"][0] == 409, results
    assert results["peer"][1]["error"]["code"] == "checkout_retired"
    assert results["peer"][1]["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0 and not gateway.charges
    with app.app_context():
        attempt = db.session.scalar(
            select(CheckoutAttempt).where(CheckoutAttempt.buyer_id == buyer_id)
        )
        assert attempt.retired_at is not None and attempt.order_id is None
        assert db.session.get(Product, product).stock == 50


def test_duplicate_wait_on_a_busy_attempt_is_bounded(world, monkeypatch):
    """Review (Low): the duplicate's wait includes the row lock. While the creator holds
    the attempt for longer than LEASE_WAIT_SECONDS, the duplicate gets a retryable 409
    (payment_attempted=true) instead of tying up a server thread; it never charges."""
    from marketplace.services import checkout as service

    app, gateway = world["app"], world["gateway"]
    email, product = world["buyers"][0], world["plenty"][0]
    payload = _payload(product, key=f"bounded-{uuid.uuid4()}")
    creator_client, creator_token = _client(app, email)
    peer_client, peer_token = _client(app, email)
    monkeypatch.setattr(service, "LEASE_WAIT_SECONDS", 0.5)
    entered, release = threading.Event(), threading.Event()
    original = service._lock_actor
    results, failures = {}, []

    def lock_actor(session, actor_id):
        if threading.current_thread().name == "creator":
            entered.set()
            assert release.wait(20)
        return original(session, actor_id)

    monkeypatch.setattr(service, "_lock_actor", lock_actor)

    def run(name, client, token):
        try:
            response = client.post("/api/checkout", json=payload, headers={"X-CSRFToken": token})
            results[name] = (response.status_code, response.json)
        except BaseException as exc:
            failures.append(exc)

    creator = threading.Thread(
        target=run, args=("creator", creator_client, creator_token), name="creator"
    )
    peer = threading.Thread(target=run, args=("peer", peer_client, peer_token), name="peer")
    creator.start()
    try:
        assert entered.wait(10), "the creator did not reach its locked phase"
        started = time.monotonic()
        peer.start()
        peer.join(timeout=10)
        assert not peer.is_alive(), "the duplicate's wait was not bounded"
        assert time.monotonic() - started < 5
    finally:
        release.set()
        creator.join(timeout=30)
    assert not failures, failures
    assert results["peer"][0] == 409, results
    assert results["peer"][1]["error"]["code"] == "conflict"
    assert results["peer"][1]["error"]["details"]["payment_attempted"] is True
    assert results["creator"][0] == 201, results
    assert gateway.calls == 1
    replay = peer_client.post("/api/checkout", json=payload, headers={"X-CSRFToken": peer_token})
    assert replay.status_code == 200 and replay.json["replayed"] is True
    with app.app_context():
        assert db.session.get(Product, product).stock == 49


def test_attempt_lock_timeout_does_not_leak_to_product_locks(world, monkeypatch):
    """Second review, Low 3: lock_timeout bounds only the attempt lock. A checkout that
    then waits on a product lock for longer than LEASE_WAIT_SECONDS must still succeed."""
    from marketplace.services import checkout as service

    app, gateway = world["app"], world["gateway"]
    product = world["plenty"][0]
    client, token = _client(app, world["buyers"][0])
    with app.app_context():
        engine = db.engine
    monkeypatch.setattr(service, "LEASE_WAIT_SECONDS", 0.3)
    results, failures = [], []

    def run():
        try:
            response = client.post(
                "/api/checkout", json=_payload(product), headers={"X-CSRFToken": token}
            )
            results.append((response.status_code, response.json))
        except BaseException as exc:
            failures.append(exc)

    with engine.connect() as locker:
        transaction = locker.begin()
        locker.execute(select(Product.id).where(Product.id == product).with_for_update())
        thread = threading.Thread(target=run)
        thread.start()
        try:
            assert _wait_for_lock_waiter(engine), "checkout did not wait on the product lock"
            time.sleep(1.0)  # Well past the 0.3 s attempt-lock limit.
        finally:
            transaction.commit()
            thread.join(timeout=30)
    assert not failures, failures
    assert results and results[0][0] == 201, results
    assert gateway.calls == 1


def _buyer_id(app, world):
    return db.session.scalar(select(User.id).where(User.email == world["buyers"][0]))


def _seller_of(app, product_id):
    with app.app_context():
        return db.session.get(Product, product_id).seller_id


def test_t42_suspension_committed_while_checkout_waits_rejects_the_checkout(world):
    """T42 race, suspension first. A transaction holding the Seller row FOR UPDATE with
    suspended=true, as the Admin handler does, makes checkout wait on its FOR SHARE
    Seller lock. After the suspension commits, checkout reads it fresh and refuses:
    no charge, no stock change, no coupon use."""
    app, gateway = world["app"], world["gateway"]
    product = world["plenty"][0]
    seller_id = _seller_of(app, product)
    client, token = _client(app, world["buyers"][0])
    with app.app_context():
        engine = db.engine
    results, failures = [], []

    def run():
        try:
            response = client.post(
                "/api/checkout",
                json=_payload(product, coupon_code=world["coupon"]),
                headers={"X-CSRFToken": token},
            )
            results.append((response.status_code, response.json))
        except BaseException as exc:
            failures.append(exc)

    with engine.connect() as admin:
        transaction = admin.begin()
        admin.execute(select(User.id).where(User.id == seller_id).with_for_update())
        admin.execute(User.__table__.update().where(User.id == seller_id).values(suspended=True))
        thread = threading.Thread(target=run)
        thread.start()
        try:
            assert _wait_for_user_row_waiter(engine), "checkout did not wait on the Seller row"
        finally:
            transaction.commit()
            thread.join(timeout=30)
    assert not failures, failures
    assert results and results[0][0] == 403, results
    assert results[0][1]["error"]["details"]["payment_attempted"] is False
    assert results[0][1]["error"]["details"]["checkout_retired"] is True
    assert gateway.calls == 0
    with app.app_context():
        attempt = db.session.scalar(
            select(CheckoutAttempt).where(CheckoutAttempt.buyer_id == _buyer_id(app, world))
        )
        assert attempt.retired_at is not None and attempt.order_id is None
        assert db.session.get(Product, product).stock == 50
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == world["coupon"]))
        assert coupon.uses_count == 0


def test_t42_checkout_holding_the_seller_lock_completes_before_admin_suspension(world):
    """T42 race, checkout first, with the REAL Admin suspend endpoint. Checkout holds the
    Seller row FOR SHARE until it commits, so the Admin's FOR UPDATE waits: the sale is
    linearized before the suspension. Every later checkout is refused."""
    app, gateway = world["app"], world["gateway"]
    product = world["plenty"][0]
    seller_id = _seller_of(app, product)
    admin_email = f"{uuid.uuid4()}@example.test"
    with app.app_context():
        admin_user = User(
            full_name="T42 Admin",
            email=admin_email,
            phone="123",
            password_hash=generate_password_hash(PASSWORD),
            is_buyer=False,
            is_admin=True,
        )
        db.session.add(admin_user)
        db.session.commit()
        admin_id, engine = admin_user.id, db.engine
    original_ports = app.extensions["checkout_ports"]
    entered, release = threading.Event(), threading.Event()

    def blocking_charge(payload):
        entered.set()  # Checkout now holds the Buyer, Seller and product locks.
        assert release.wait(20)
        return gateway.charge_gateway(payload)

    app.extensions["checkout_ports"] = dataclasses.replace(
        original_ports, charge_gateway=blocking_charge
    )
    buyer_client, buyer_token = _client(app, world["buyers"][0])
    admin_client, admin_token = _client(app, admin_email)
    results, failures = {}, []

    def run(name, call):
        try:
            response = call()
            results[name] = (response.status_code, response.json)
        except BaseException as exc:
            failures.append(exc)

    checkout = threading.Thread(
        target=run,
        args=(
            "checkout",
            lambda: buyer_client.post(
                "/api/checkout", json=_payload(product), headers={"X-CSRFToken": buyer_token}
            ),
        ),
    )
    suspend = threading.Thread(
        target=run,
        args=(
            "suspend",
            lambda: admin_client.post(
                f"/api/admin/accounts/{seller_id}/suspend",
                json={},
                headers={"X-CSRFToken": admin_token},
            ),
        ),
    )
    try:
        checkout.start()
        assert entered.wait(10), "checkout did not reach the gateway"
        suspend.start()
        assert _wait_for_user_row_waiter(engine), "the suspension did not wait for checkout"
        assert suspend.is_alive()
    finally:
        release.set()
        checkout.join(timeout=30)
        if suspend.ident is not None:
            suspend.join(timeout=30)
        app.extensions["checkout_ports"] = original_ports
    try:
        assert not failures, failures
        assert results["checkout"][0] == 201, results
        assert results["suspend"][0] == 200, results
        assert gateway.calls == 1
        with app.app_context():
            assert db.session.get(User, seller_id).suspended is True
        later = buyer_client.post(
            "/api/checkout", json=_payload(product), headers={"X-CSRFToken": buyer_token}
        )
        assert later.status_code == 403 and gateway.calls == 1
    finally:
        with app.app_context():
            db.session.execute(delete(User).where(User.id == admin_id))
            db.session.commit()
