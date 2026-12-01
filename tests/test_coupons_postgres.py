"""PostgreSQL concurrency evidence for the real coupon module (A15, T10).

Real threads, real HTTP requests, independent PostgreSQL connections and a barrier.
Checkout runs with the REAL coupon module (tests/checkout_fakes.ports switches it in);
inventory is also real; only the gateway remains fake until Nour's module lands.
The two-buyer and one-buyer-two-key races live in tests/test_checkout_postgres.py and
also exercise this module; the cases here widen them to many parallel requests and
add the Finance duplicate-code race.
"""

import json
import os
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, event, func, select, text
from sqlalchemy.orm import Session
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
from tests.test_product_api_postgres import wait_for_locks

pytestmark = pytest.mark.postgres
PASSWORD = "TestOnly-Coupons!2026"
PARALLEL = 8


@pytest.fixture
def world():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated migrated PostgreSQL test database")
    assert url.startswith("postgresql+psycopg://")
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "coupon-postgres-test-key-" * 3,
            "SQLALCHEMY_DATABASE_URI": url,
            "RATELIMIT_ENABLED": False,
        }
    )
    gateway = FakeGateway(delay=0.2)  # Hold the coupon row lock while rivals queue.
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    password_hash = generate_password_hash(PASSWORD)
    ids = {"users": [], "products": [], "coupons": []}

    def user(**roles):
        account = User(
            full_name="Coupon Race",
            email=f"{uuid.uuid4()}@example.test",
            phone="123",
            password_hash=password_hash,
            **roles,
        )
        db.session.add(account)
        db.session.flush()
        ids["users"].append(account.id)
        return account

    def coupon(prefix, kind, value, max_uses, creator):
        now = datetime.now(UTC)
        row = Coupon(
            code=f"{prefix}{uuid.uuid4().hex[:12].upper()}",
            type=kind,
            value=value,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=1),
            max_uses=max_uses,
            created_by=creator.id,
        )
        db.session.add(row)
        db.session.flush()
        ids["coupons"].append(row.id)
        return row.code

    with app.app_context():
        seller = user(is_seller=True, seller_verified=True, store_name="Coupon Race Store")
        finance = user(is_buyer=False, is_finance=True)
        buyers = [user() for _ in range(PARALLEL)]
        for _ in range(PARALLEL):
            product = Product(
                seller_id=seller.id,
                name=f"Coupon race {uuid.uuid4()}",
                description="Concurrency fixture",
                price_cents=1000,
                stock=50,
                status="Published",
            )
            db.session.add(product)
            db.session.flush()
            ids["products"].append(product.id)
        state = {
            "app": app,
            "gateway": gateway,
            "buyers": [b.email for b in buyers],
            "finance": finance.email,
            "products": list(ids["products"]),
            "cap_two": coupon("CAPTWO", "fixed", 100, 2, finance),
            "per_buyer": coupon("ONEEACH", "percentage", 10, 1000, finance),
        }
        db.session.commit()
    try:
        yield state
    finally:
        with app.app_context():
            db.session.rollback()
            users = ids["users"]
            orders = select(Order.id).where(Order.buyer_id.in_(users))
            created = select(Coupon.id).where(Coupon.created_by.in_(users))
            db.session.execute(delete(CouponUse).where(CouponUse.buyer_id.in_(users)))
            db.session.execute(delete(CheckoutAttempt).where(CheckoutAttempt.buyer_id.in_(users)))
            db.session.execute(delete(Payment).where(Payment.order_id.in_(orders)))
            db.session.execute(delete(OrderItem).where(OrderItem.order_id.in_(orders)))
            db.session.execute(delete(Order).where(Order.buyer_id.in_(users)))
            db.session.execute(delete(Coupon).where(Coupon.id.in_(created)))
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


def _watch_lock_waits(engine, done, seen):
    """Poll pg_stat_activity until `done`; record any request blocked on a lock."""
    with engine.connect() as observer:
        while not done.is_set() and not seen:
            waiting = observer.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                    " AND pid <> pg_backend_pid() AND backend_type = 'client backend'"
                    " AND wait_event_type = 'Lock'"
                )
            )
            observer.rollback()  # pg_stat_activity is a per-transaction snapshot.
            if waiting:
                seen.append(waiting)
            time.sleep(0.005)


def _race(app, requests, *, require_lock_wait=False):
    """requests: list of (email, path, payload). Start every POST at the same instant.

    With require_lock_wait, a separate connection watches pg_stat_activity and the race
    fails unless at least one request was blocked on a lock. In these races only the
    coupon row is contended (distinct products and keys; the buyer lock is FOR SHARE),
    so a pass proves the requests overlapped instead of running one after another.
    """
    prepared = [(*_client(app, email), path, payload) for email, path, payload in requests]
    barrier = threading.Barrier(len(prepared))
    results = [None] * len(prepared)
    done, seen = threading.Event(), []
    watcher = None
    if require_lock_wait:
        with app.app_context():
            engine = db.engine
        watcher = threading.Thread(target=_watch_lock_waits, args=(engine, done, seen))
        watcher.start()

    def run(index, client, token, path, payload):
        barrier.wait()
        response = client.post(path, json=payload, headers={"X-CSRFToken": token})
        results[index] = (response.status_code, response.json)

    threads = [
        threading.Thread(target=run, args=(i, *request)) for i, request in enumerate(prepared)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    done.set()
    if watcher is not None:
        watcher.join(timeout=10)
    assert all(result is not None for result in results), "a request thread did not finish"
    if require_lock_wait:
        assert seen, "no request waited on a lock: the race did not overlap"
    return results


def _checkout(product_id, code):
    return {
        "items": [{"product_id": product_id, "quantity": 1}],
        "shipping_address": "Race Street, Beirut",
        "test_card_label": "TEST-APPROVE",
        "idempotency_key": f"coupon-race-{uuid.uuid4()}",
        "coupon_code": code,
    }


def _redeemed(app, code):
    with app.app_context():
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == code))
        rows = db.session.scalar(
            select(func.count()).select_from(CouponUse).where(CouponUse.coupon_id == coupon.id)
        )
        discounted = db.session.scalar(
            select(func.count())
            .select_from(Order)
            .where(Order.coupon_id == coupon.id, Order.status == "Paid")
        )
        return coupon.uses_count, rows, discounted


def test_many_buyers_racing_for_a_two_use_coupon_redeem_it_exactly_twice(world):
    app, gateway, code = world["app"], world["gateway"], world["cap_two"]
    # Different buyers and products: only the coupon row lock serializes the requests.
    requests = [
        (email, "/api/checkout", _checkout(product, code))
        for email, product in zip(world["buyers"], world["products"], strict=True)
    ]
    results = _race(app, requests, require_lock_wait=True)
    statuses = sorted(status for status, _ in results)
    assert statuses == [201, 201] + [409] * (PARALLEL - 2), results
    assert _redeemed(app, code) == (2, 2, 2)
    assert gateway.calls == 2  # Every loser was refused in the locked quote, before charging.


def test_one_buyer_sending_one_code_in_parallel_gets_one_discount(world):
    """Abuse case: one Buyer fires the same once-per-buyer code many times at once."""
    app, gateway, code = world["app"], world["gateway"], world["per_buyer"]
    email = world["buyers"][0]
    requests = [(email, "/api/checkout", _checkout(product, code)) for product in world["products"]]
    results = _race(app, requests, require_lock_wait=True)
    statuses = sorted(status for status, _ in results)
    assert statuses == [201] + [409] * (PARALLEL - 1), results
    assert _redeemed(app, code) == (1, 1, 1)
    assert gateway.calls == 1


def test_preview_never_reserves_or_waits_for_a_checkout_holding_the_coupon(world):
    """A checkout holds the coupon row FOR UPDATE during a slow gateway call; previews
    by other Buyers still answer at once, reserve nothing, and the checkout redeems."""
    app, code = world["app"], world["cap_two"]
    gateway = FakeGateway(delay=3.0)
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    viewers = [_client(app, email) for email in world["buyers"][1:]]
    buyer, token = _client(app, world["buyers"][0])
    result = {}
    checkout = threading.Thread(
        target=lambda: result.update(
            response=buyer.post(
                "/api/checkout",
                json=_checkout(world["products"][0], code),
                headers={"X-CSRFToken": token},
            )
        )
    )
    checkout.start()
    for _ in range(200):  # The charge starts only after the locked coupon quote.
        if gateway.calls:
            break
        time.sleep(0.01)
    assert gateway.calls == 1
    item = _checkout(world["products"][1], code)["items"]
    previews = [
        client.post(
            "/api/coupons/preview",
            json={"items": item, "coupon_code": code},
            headers={"X-CSRFToken": viewer_token},
        )
        for client, viewer_token in viewers
    ]
    assert checkout.is_alive(), "previews must finish while the coupon lock is still held"
    assert [p.status_code for p in previews] == [200] * len(viewers)
    assert all(p.json["discount_cents"] == 100 for p in previews)
    checkout.join(timeout=30)
    assert result["response"].status_code == 201, result["response"].json
    assert _redeemed(app, code) == (1, 1, 1)  # Only the real checkout used the coupon.


def test_concurrent_finance_creates_of_one_code_store_one_coupon(world):
    app = world["app"]
    code = f"DUP{uuid.uuid4().hex[:12].upper()}"
    now = datetime.now(UTC)
    body = {
        "code": code,
        "type": "fixed",
        "value": 250,
        "valid_from": (now - timedelta(days=1)).isoformat(),
        "valid_until": (now + timedelta(days=1)).isoformat(),
        "max_uses": 5,
    }
    results = _race(app, [(world["finance"], "/api/finance/coupons", body)] * 4)
    assert sorted(status for status, _ in results) == [201, 409, 409, 409], results
    with app.app_context():
        assert (
            db.session.scalar(select(func.count()).select_from(Coupon).where(Coupon.code == code))
            == 1
        )


def test_create_that_loses_the_unique_index_race_is_a_conflict(world):
    """Deterministic: the request's pre-check sees no coupon, then blocks on the unique
    index behind an uncommitted INSERT of the same code; it must answer 409, not 500."""
    app = world["app"]
    code = f"IDX{uuid.uuid4().hex[:12].upper()}"
    now = datetime.now(UTC)
    body = {
        "code": code,
        "type": "fixed",
        "value": 250,
        "valid_from": (now - timedelta(days=1)).isoformat(),
        "valid_until": (now + timedelta(days=1)).isoformat(),
        "max_uses": 5,
    }
    client, token = _client(app, world["finance"])
    result = {}
    with app.app_context():
        finance_id = db.session.scalar(select(User.id).where(User.email == world["finance"]))
        db.session.remove()
        with db.engine.connect() as holder, db.engine.connect() as observer:
            transaction = holder.begin()
            holder.execute(
                Coupon.__table__.insert().values(
                    id=str(uuid.uuid4()),
                    code=code,
                    type="fixed",
                    value=1,
                    valid_from=now,
                    valid_until=now + timedelta(days=1),
                    max_uses=1,
                    uses_count=0,
                    created_by=finance_id,
                )
            )
            thread = threading.Thread(
                target=lambda: result.update(
                    response=client.post(
                        "/api/finance/coupons", json=body, headers={"X-CSRFToken": token}
                    )
                )
            )
            thread.start()
            blocked = False
            for _ in range(200):
                blocked = observer.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                        " AND wait_event_type = 'Lock' AND query LIKE 'INSERT INTO coupons%'"
                    )
                )
                observer.rollback()  # pg_stat_activity is a per-transaction snapshot.
                if blocked:
                    break
                time.sleep(0.05)
            transaction.commit()
            thread.join(timeout=30)
    assert blocked, "the API insert never waited on the unique index"
    response = result["response"]
    assert response.status_code == 409 and response.json["error"]["code"] == "conflict"
    with app.app_context():
        stored = db.session.scalar(select(Coupon).where(Coupon.code == code))
        assert stored.value == 1  # The holder's row; the API request created nothing.


def test_accounts_sharing_a_verified_phone_race_for_only_one_redemption(world):
    # Real coupon row locks, constraints and transactions; fake gateway only.
    from marketplace.phone import identity

    app, gateway, code = world["app"], world["gateway"], world["per_buyer"]
    app.config.update(
        COUPON_REQUIRE_VERIFIED_PHONE=True, PHONE_IDENTITY_HMAC_KEY="phone-race-key-" * 4
    )
    with app.app_context():
        for user in db.session.scalars(select(User).where(User.email.in_(world["buyers"]))):
            user.phone = "+96170123456"
            user.verified_phone_key = identity(user.phone)
        db.session.commit()
    requests = [
        (email, "/api/checkout", _checkout(product, code))
        for email, product in zip(world["buyers"], world["products"], strict=True)
    ]
    results = _race(app, requests, require_lock_wait=True)
    assert sorted(status for status, _ in results) == [201] + [409] * (PARALLEL - 1)
    assert _redeemed(app, code) == (1, 1, 1)
    assert gateway.calls == 1
    with app.app_context():
        uses = db.session.scalars(select(CouponUse).join(Coupon).where(Coupon.code == code)).all()
        assert uses[0].verified_phone_key == identity("+96170123456")


@pytest.mark.parametrize("change", ["suspension", "version", "role", "none"])
def test_finance_create_waiting_on_the_actor_lock_sees_the_committed_change(world, change):
    """A real PostgreSQL wait: an Admin-style transaction holds the Finance user's row
    (FOR UPDATE) and changes it while the request is already past the central guard.
    The handler's FOR SHARE lock must wait, then authorize on the committed row."""
    app = world["app"]
    code = f"LOCK{uuid.uuid4().hex[:12].upper()}"
    now = datetime.now(UTC)
    body = {
        "code": code,
        "type": "fixed",
        "value": 250,
        "valid_from": (now - timedelta(days=1)).isoformat(),
        "valid_until": (now + timedelta(days=1)).isoformat(),
        "max_uses": 5,
    }
    client, token = _client(app, world["finance"])
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    with app.app_context():
        engine = db.engine
    ready, pids = threading.Event(), []

    def observe(state):
        statement = state.statement
        if pids or not state.is_select or getattr(statement, "_for_update_arg", None) is None:
            return
        assert statement.column_descriptions[0]["entity"] is User
        state.session.execute(text("SET LOCAL statement_timeout = '10s'"))
        pids.append(state.session.scalar(text("SELECT pg_backend_pid()")))
        ready.set()

    result = {}
    with Session(engine) as blocker:
        actor = blocker.scalar(select(User).where(User.email == world["finance"]).with_for_update())
        finance_id = actor.id
        if change == "suspension":
            actor.suspended = True
        elif change == "version":
            actor.session_version += 1
        elif change == "role":
            actor.is_finance, actor.is_admin = False, True
        blocker.flush()
        event.listen(Session, "do_orm_execute", observe)
        try:
            thread = threading.Thread(
                target=lambda: result.update(
                    response=client.post(
                        "/api/finance/coupons", json=body, headers={"X-CSRFToken": token}
                    )
                )
            )
            thread.start()
            try:
                assert ready.wait(5), "the request never reached its actor lock"
                wait_for_locks(engine, pids)  # Proves it is blocked behind the holder.
            finally:
                blocker.commit()
            thread.join(timeout=15)
        finally:
            event.remove(Session, "do_orm_execute", observe)
    response = result["response"]
    with app.app_context():
        stored = db.session.scalar(
            select(func.count()).select_from(Coupon).where(Coupon.code == code)
        )
    rows = [r for r in records if r.get("action") == "coupon.create"]
    if change == "none":
        assert response.status_code == 201, response.json
        assert stored == 1
        assert [r["decision"] for r in rows if r["event"] == "authorization"] == ["allow"] * 2
        assert [r["event"] for r in records if r["event"] != "authorization"] == ["coupon_created"]
        return
    assert response.status_code == 403, response.json
    assert response.json["error"]["code"] == "forbidden"
    assert stored == 0
    assert not [r for r in records if r["event"] != "authorization"]  # No success event.
    assert [r["decision"] for r in rows] == ["allow", "deny"], rows
    expected = (
        ("RBAC", "role_not_permitted") if change == "role" else ("account", "session_invalid")
    )
    assert (rows[-1]["policy"], rows[-1]["reason"]) == expected
    assert rows[-1]["actor_id"] == finance_id
    assert rows[-1]["request_id"] == response.json["error"]["request_id"]


@pytest.mark.parametrize("change", ["suspension", "version", "role", "expiry"])
def test_finance_create_rechecks_after_actor_lock_wait(world, monkeypatch, change):
    """A committed revocation wins over an already-authorized waiting POST."""
    import json

    from marketplace import auth
    from tests.test_checkout_postgres import _wait_for_user_row_waiter
    from tests.test_coupons import definition

    app = world["app"]
    client, token = _client(app, world["finance"])
    code = "REVOKE" + uuid.uuid4().hex[:16].upper()
    records, results, failures = [], [], []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    with client.session_transaction() as cookie:
        issued = cookie["authenticated_at"]
    clock = [issued]
    monkeypatch.setattr(auth, "session_now", lambda: clock[0])
    with app.app_context():
        engine = db.engine
        actor_id = db.session.scalar(select(User.id).where(User.email == world["finance"]))

    def create():
        try:
            response = client.post(
                "/api/finance/coupons",
                json=definition(code=code),
                headers={"X-CSRFToken": token},
            )
            results.append((response.status_code, response.json))
        except BaseException as exc:
            failures.append(exc)

    with engine.connect() as writer:
        transaction = writer.begin()
        writer.execute(select(User.id).where(User.id == actor_id).with_for_update())
        values = {
            "suspension": {"suspended": True},
            "version": {"session_version": 2},
            "role": {"is_finance": False, "is_admin": True},
        }
        if change != "expiry":
            writer.execute(
                User.__table__.update().where(User.id == actor_id).values(**values[change])
            )
        thread = threading.Thread(target=create)
        thread.start()
        try:
            assert _wait_for_user_row_waiter(engine), "Finance POST did not wait for actor lock"
            if change == "expiry":
                clock[0] = issued + app.config["AUTH_SESSION_MAX_AGE_SECONDS"]
        finally:
            transaction.commit()
            thread.join(timeout=30)
    assert not thread.is_alive() and not failures
    assert results[0][0] == 403
    assert results[0][1]["error"]["code"] == "forbidden"
    with app.app_context():
        assert db.session.scalar(select(Coupon.id).where(Coupon.code == code)) is None
    decisions = [
        r for r in records if r["event"] == "authorization" and r["action"] == "coupon.create"
    ]
    assert [r["decision"] for r in decisions] == ["allow", "deny"]
    assert decisions[-1]["actor_id"] == actor_id
    assert not any(r["event"] == "coupon_created" for r in records)
