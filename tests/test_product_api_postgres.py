"""Product API lock/recheck tests with real PostgreSQL and independent connections.

Direct inventory tests use no gateway. Checkout cases use real inventory/coupons
and a fake gateway; they do not establish full payment integration.
"""

import json
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from marketplace import create_app, product_routes
from marketplace.models import CheckoutAttempt, Order, OrderItem, Payment, Product, User, db
from marketplace.seed import DEMO_PASSWORD
from marketplace.services.inventory import decrement_stock, load_checkout_products
from tests import checkout_fakes
from tests.conftest import csrf

pytestmark = pytest.mark.postgres
BASE = "/api/seller/products"


@pytest.fixture
def world(demo_hash):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated migrated PostgreSQL test database")
    assert url.startswith("postgresql+psycopg://")
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "product-postgres-test-key-" * 3,
            "SQLALCHEMY_DATABASE_URI": url,
            "RATELIMIT_ENABLED": False,
        }
    )
    app.extensions["checkout_ports"] = checkout_fakes.ports()
    with app.app_context():
        users = {}
        for name in ("seller", "buyer", "other"):
            account = User(
                full_name="Product API Test",
                email=f"{uuid.uuid4()}@example.test",
                phone="123",
                password_hash=demo_hash,
                is_seller=name != "buyer",
                seller_verified=name == "seller",
            )
            db.session.add(account)
            db.session.flush()
            users[name] = (account.id, account.email)
        products = []
        for owner, status in [("seller", "Published"), ("seller", "Draft"), ("other", "Draft")]:
            product = Product(
                seller_id=users[owner][0],
                name="Original name",
                description="Original text",
                price_cents=1000,
                stock=5,
                status=status,
            )
            db.session.add(product)
            db.session.flush()
            products.append(product.id)
        db.session.commit()
        engine = db.engine
    try:
        yield {"app": app, "engine": engine, "users": users, "products": products}
    finally:
        with app.app_context():
            db.session.rollback()
            user_ids = [value[0] for value in users.values()]
            orders = select(Order.id).where(Order.buyer_id.in_(user_ids))
            db.session.execute(
                delete(CheckoutAttempt).where(CheckoutAttempt.buyer_id.in_(user_ids))
            )
            db.session.execute(delete(Payment).where(Payment.order_id.in_(orders)))
            db.session.execute(delete(OrderItem).where(OrderItem.order_id.in_(orders)))
            db.session.execute(delete(Order).where(Order.buyer_id.in_(user_ids)))
            db.session.execute(delete(Product).where(Product.seller_id.in_(user_ids)))
            db.session.execute(delete(User).where(User.id.in_(user_ids)))
            db.session.commit()
            db.session.remove()
            engine.dispose()


def client_for(world, name):
    client = world["app"].test_client()
    response = client.post(
        "/api/auth/login",
        json={"email": world["users"][name][1], "password": DEMO_PASSWORD},
        headers=csrf(client),
    )
    assert response.status_code == 200
    return client, csrf(client)


def wait_for_locks(engine, pids):
    deadline = time.monotonic() + 5
    with engine.connect() as observer:
        while time.monotonic() < deadline:
            if all(
                observer.scalar(
                    text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"), {"pid": pid}
                )
                for pid in pids
            ):
                return
            time.sleep(0.02)
    pytest.fail("All expected product API operations must actually wait on PostgreSQL locks")


def observe_actor_lock(monkeypatch):
    original = product_routes._lock_actor
    ready = Event()
    pids = []

    def observed(session, actor_id):
        session.execute(text("SET LOCAL statement_timeout = '10s'"))
        pids.append(session.scalar(text("SELECT pg_backend_pid()")))
        ready.set()
        return original(session, actor_id)

    monkeypatch.setattr(product_routes, "_lock_actor", observed)
    return ready, pids


@pytest.mark.parametrize("change", ["verification", "role", "suspension", "session"])
def test_mutation_rechecks_actor_after_a_concurrent_commit(world, monkeypatch, change):
    client, headers = client_for(world, "seller")
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    world["app"].extensions["audit_logger"] = Recorder()
    ready, pids = observe_actor_lock(monkeypatch)
    pid = world["products"][1]
    values = {
        "verification": {"seller_verified": False},
        "role": {"is_seller": False, "seller_verified": False},
        "suspension": {"suspended": True, "session_version": 2},
        "session": {"session_version": 2},
    }[change]
    with Session(world["engine"]) as writer, ThreadPoolExecutor(max_workers=1) as pool:
        writer.execute(update(User).where(User.id == world["users"]["seller"][0]).values(**values))
        future = pool.submit(client.post, f"{BASE}/{pid}/publish", headers=headers)
        try:
            assert ready.wait(5)
            wait_for_locks(world["engine"], pids)
            writer.commit()
        finally:
            writer.rollback()
        response = future.result(timeout=12)
    assert response.status_code == 403
    denials = [
        record
        for record in records
        if record["event"] == "authorization"
        and record["action"] == "product.publish"
        and record["decision"] == "deny"
    ]
    assert len(denials) == 1
    assert denials[0]["actor_id"] == world["users"]["seller"][0]
    assert denials[0]["request_id"] == response.headers["X-Request-ID"]
    if change in {"session", "suspension"}:
        assert (denials[0]["policy"], denials[0]["reason"]) == ("account", "session_revoked")
    assert not [record for record in records if record["event"].startswith("product_")]
    assert "session_version" not in json.dumps(records)
    with Session(world["engine"]) as session:
        assert session.get(Product, pid).status == "Draft"


@pytest.mark.parametrize("change", ["owner", "publication"])
def test_mutation_rechecks_product_after_a_concurrent_commit(world, monkeypatch, change):
    account = "other" if change == "publication" else "seller"
    client, headers = client_for(world, account)
    ready, pids = observe_actor_lock(monkeypatch)
    pid = world["products"][2 if change == "publication" else 1]
    values = (
        {"status": "Published"}
        if change == "publication"
        else {"seller_id": world["users"]["other"][0]}
    )
    with Session(world["engine"]) as writer, ThreadPoolExecutor(max_workers=1) as pool:
        writer.execute(update(Product).where(Product.id == pid).values(**values))
        future = pool.submit(
            client.patch, f"{BASE}/{pid}", json={"name": "Forbidden"}, headers=headers
        )
        try:
            assert ready.wait(5)
            wait_for_locks(world["engine"], pids)
            writer.commit()
        finally:
            writer.rollback()
        assert future.result(timeout=12).status_code == 403
    with Session(world["engine"]) as session:
        assert session.get(Product, pid).name == "Original name"


def test_metadata_edit_waits_for_inventory_and_preserves_stock_decrement(world, monkeypatch):
    client, headers = client_for(world, "seller")
    ready, pids = observe_actor_lock(monkeypatch)
    pid = world["products"][0]
    requested = [{"product_id": pid, "quantity": 2}]
    with Session(world["engine"]) as inventory, ThreadPoolExecutor(max_workers=1) as pool:
        products = load_checkout_products(inventory, requested, lock=True)
        future = pool.submit(
            client.patch, f"{BASE}/{pid}", json={"name": "Updated name"}, headers=headers
        )
        try:
            assert ready.wait(5)
            wait_for_locks(world["engine"], pids)
            decrement_stock(inventory, products, requested)
            inventory.commit()
        finally:
            inventory.rollback()
        response = future.result(timeout=12)
    assert response.status_code == 200
    assert response.json["product"]["stock"] == 3
    with Session(world["engine"]) as session:
        product = session.get(Product, pid)
        assert (product.name, product.stock) == ("Updated name", 3)


def test_parallel_partial_updates_preserve_both_changes(world, monkeypatch):
    prepared = [client_for(world, "seller") for _ in range(2)]
    original = product_routes._lock_actor
    start = Barrier(3, timeout=5)
    pids = []

    def synchronized(session, actor_id):
        session.execute(text("SET LOCAL statement_timeout = '10s'"))
        pids.append(session.scalar(text("SELECT pg_backend_pid()")))
        start.wait()
        return original(session, actor_id)

    monkeypatch.setattr(product_routes, "_lock_actor", synchronized)
    pid = world["products"][0]
    with Session(world["engine"]) as gate, ThreadPoolExecutor(max_workers=2) as pool:
        gate.execute(select(Product).where(Product.id == pid).with_for_update())
        futures = [
            pool.submit(client.patch, f"{BASE}/{pid}", headers=headers, json=payload)
            for (client, headers), payload in zip(
                prepared, [{"name": "New name"}, {"description": "New text"}], strict=True
            )
        ]
        try:
            start.wait()
            wait_for_locks(world["engine"], pids)
        finally:
            gate.rollback()
        assert [f.result(timeout=12).status_code for f in futures] == [200, 200]
    with Session(world["engine"]) as session:
        product = session.get(Product, pid)
        assert (product.name, product.description, product.stock) == ("New name", "New text", 5)


def test_stock_edit_before_checkout_is_seen_before_any_charge(world, monkeypatch):
    seller, seller_headers = client_for(world, "seller")
    buyer, buyer_headers = client_for(world, "buyer")
    edit_locked, release_edit, checkout_ready = Event(), Event(), Event()
    checkout_pid = []
    original_authorize = product_routes.authorize

    def hold_edit(actor, action, context):
        decision = original_authorize(actor, action, context)
        if action == "product.update" and decision.allowed:
            edit_locked.set()
            assert release_edit.wait(15), "test did not release the locked edit"
        return decision

    monkeypatch.setattr(product_routes, "authorize", hold_edit)

    def observed_loader(session, requested, *, lock):
        session.execute(text("SET LOCAL statement_timeout = '10s'"))
        checkout_pid.append(session.scalar(text("SELECT pg_backend_pid()")))
        checkout_ready.set()
        return load_checkout_products(session, requested, lock=lock)

    gateway = checkout_fakes.FakeGateway()
    world["app"].extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, load_checkout_products=observed_loader
    )
    pid = world["products"][0]
    payload = {
        "items": [{"product_id": pid, "quantity": 1}],
        "shipping_address": "Test address",
        "test_card_label": "TEST-APPROVE",
        "idempotency_key": f"product-{uuid.uuid4()}",
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        edit = pool.submit(seller.patch, f"{BASE}/{pid}", json={"stock": 0}, headers=seller_headers)
        try:
            assert edit_locked.wait(5)
            checkout = pool.submit(buyer.post, "/api/checkout", json=payload, headers=buyer_headers)
            assert checkout_ready.wait(5)
            wait_for_locks(world["engine"], checkout_pid)
        finally:
            release_edit.set()
        assert edit.result(timeout=12).status_code == 200
        assert checkout.result(timeout=12).status_code == 409
    assert gateway.calls == 0
    with Session(world["engine"]) as session:
        assert session.get(Product, pid).stock == 0
        assert (
            session.scalar(select(Order.id).where(Order.buyer_id == world["users"]["buyer"][0]))
            is None
        )


def _checkout_before_patch(world, monkeypatch, patch, expected_stock):
    seller, seller_headers = client_for(world, "seller")
    buyer, buyer_headers = client_for(world, "buyer")
    charged, release_charge = Event(), Event()
    gateway = checkout_fakes.FakeGateway()

    def held_gateway(payload):
        result = gateway.charge_gateway(payload)
        charged.set()
        assert release_charge.wait(15), "test did not release checkout"
        return result

    world["app"].extensions["checkout_ports"] = checkout_fakes.ports(charge_gateway=held_gateway)
    ready, pids = observe_actor_lock(monkeypatch)
    before_patch = []
    original_authorize = product_routes.authorize

    def capture_locked_stock(actor, action, context):
        decision = original_authorize(actor, action, context)
        if action == "product.update" and decision.allowed:
            before_patch.append(context["resource"].stock)
        return decision

    monkeypatch.setattr(product_routes, "authorize", capture_locked_stock)
    pid = world["products"][0]
    payload = {
        "items": [{"product_id": pid, "quantity": 2}],
        "shipping_address": "Test address",
        "test_card_label": "TEST-APPROVE",
        "idempotency_key": f"product-{uuid.uuid4()}",
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        checkout = pool.submit(buyer.post, "/api/checkout", json=payload, headers=buyer_headers)
        try:
            assert charged.wait(5)
            edit = pool.submit(
                seller.patch,
                f"{BASE}/{pid}",
                json=patch,
                headers=seller_headers,
            )
            assert ready.wait(5)
            wait_for_locks(world["engine"], pids)
        finally:
            release_charge.set()
        paid = checkout.result(timeout=12)
        assert paid.status_code == 201
        edited = edit.result(timeout=12)
        assert edited.status_code == 200
        assert edited.json["product"]["stock"] == expected_stock
    assert gateway.calls == 1
    assert before_patch == [3]  # Checkout's 5 - 2 committed before the locked PATCH read.
    with Session(world["engine"]) as session:
        product = session.get(Product, pid)
        assert (product.stock, product.name, product.price_cents) == (expected_stock, "New name", 1)
        item = session.scalar(
            select(OrderItem).where(OrderItem.order_id == paid.json["order"]["id"])
        )
        assert (item.name, item.unit_price_cents, item.quantity) == ("Original name", 1000, 2)
        order = session.get(Order, paid.json["order"]["id"])
        assert (order.status, order.total_cents) == ("Paid", 2000)


def test_checkout_before_metadata_edit_keeps_stock_and_order_snapshots(world, monkeypatch):
    _checkout_before_patch(world, monkeypatch, {"name": "New name", "price_cents": 1}, 3)


def test_checkout_before_absolute_stock_patch_replaces_stock_without_rewriting_snapshots(
    world, monkeypatch
):
    _checkout_before_patch(
        world, monkeypatch, {"stock": 9, "name": "New name", "price_cents": 1}, 9
    )
