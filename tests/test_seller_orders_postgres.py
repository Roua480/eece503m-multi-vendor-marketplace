"""Real PostgreSQL shipping races over fixture orders; no gateway is used."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from marketplace import seller_order_routes
from marketplace.models import Order, OrderItem, Product, User, db
from tests.test_product_api_postgres import client_for, wait_for_locks
from tests.test_product_api_postgres import world as world
from tests.test_seller_orders import BASE, make_order

pytestmark = pytest.mark.postgres


@pytest.fixture(autouse=True)
def order_fixtures(world):
    # Reuse independent users/app/engine/cleanup, but remove unused checkout
    # test ports: these tests create historical fixtures, never call a gateway.
    world["app"].extensions.pop("checkout_ports", None)
    with world["app"].app_context():
        world["orders"] = {}
        for state in ("Paid", "Failed", "Shipped", "Delivered"):
            world["orders"][state] = make_order(
                db.session,
                world["users"]["buyer"][0],
                world["users"]["seller"][0],
                world["products"][0],
                status=state,
            ).id
        db.session.commit()


@pytest.fixture
def audit(world):
    records = []

    class Recorder:
        def info(self, value):
            record = json.loads(value)
            if record["event"] == "order_state_change":
                with Session(world["engine"]) as reader:
                    assert reader.get(Order, record["resource_id"]).status == "Shipped"
            records.append(record)

    world["app"].extensions["audit_logger"] = Recorder()
    return records


def shipping_events(records):
    return [
        r for r in records if r["event"] == "order_state_change" and r["action"] == "order.ship"
    ]


def test_concurrent_shipping_has_one_transition_and_preserves_winning_tracking(
    world, audit, monkeypatch
):
    prepared = [client_for(world, "seller") for _ in range(2)]
    start = Barrier(3, timeout=5)
    pids = []
    original = seller_order_routes._lock_order

    def synchronized(session, order_id):
        session.execute(text("SET LOCAL statement_timeout = '10s'"))
        pids.append(session.scalar(text("SELECT pg_backend_pid()")))
        start.wait()
        return original(session, order_id)

    monkeypatch.setattr(seller_order_routes, "_lock_order", synchronized)
    oid = world["orders"]["Paid"]
    with Session(world["engine"]) as gate, ThreadPoolExecutor(max_workers=2) as pool:
        gate.execute(select(Order).where(Order.id == oid).with_for_update())
        futures = [
            pool.submit(
                client.post,
                f"{BASE}/{oid}/ship",
                headers=headers,
                json={"tracking_number": tracking},
            )
            for (client, headers), tracking in zip(prepared, ["RACE-A", "RACE-B"], strict=True)
        ]
        try:
            start.wait()
            wait_for_locks(
                world["engine"], pids
            )  # Both passed the Paid gate before either can commit.
        finally:
            gate.rollback()
        responses = [future.result(timeout=12) for future in futures]
    assert sorted(response.status_code for response in responses) == [200, 403]
    winner = next(response for response in responses if response.status_code == 200)
    loser = next(response for response in responses if response.status_code == 403)
    with Session(world["engine"]) as session:
        order = session.get(Order, oid)
        assert (order.status, order.tracking_number) == (
            "Shipped",
            winner.json["order"]["tracking_number"],
        )
        assert order.tracking_number in {"RACE-A", "RACE-B"}
        item = session.scalar(select(OrderItem).where(OrderItem.order_id == oid))
        assert (item.name, item.quantity, item.unit_price_cents) == ("Historical notebook", 2, 1250)
        assert order.total_cents == 2500 and session.get(Product, world["products"][0]).stock == 5
    events = shipping_events(audit)
    assert len(events) == 1
    assert (events[0]["from_state"], events[0]["to_state"]) == ("Paid", "Shipped")
    assert events[0]["request_id"] == winner.headers["X-Request-ID"]
    denials = [
        r
        for r in audit
        if r["event"] == "authorization" and r["action"] == "order.ship" and r["decision"] == "deny"
    ]
    assert len(denials) == 1 and denials[0]["policy"] == "P4"
    assert denials[0]["request_id"] == loser.headers["X-Request-ID"]


@pytest.mark.parametrize("change", ["session", "suspension", "role"])
def test_shipping_rechecks_committed_actor_changes_and_audits_denial(
    world, audit, monkeypatch, change
):
    client, headers = client_for(world, "seller")
    ready, pids = Event(), []
    original = seller_order_routes._lock_actor

    def observed(session, actor_id):
        session.execute(text("SET LOCAL statement_timeout = '10s'"))
        pids.append(session.scalar(text("SELECT pg_backend_pid()")))
        ready.set()
        return original(session, actor_id)

    monkeypatch.setattr(seller_order_routes, "_lock_actor", observed)
    values = {
        "session": {"session_version": 2},
        "suspension": {"suspended": True, "session_version": 2},
        "role": {"is_seller": False, "seller_verified": False},
    }[change]
    oid = world["orders"]["Paid"]
    with Session(world["engine"]) as writer, ThreadPoolExecutor(max_workers=1) as pool:
        writer.execute(update(User).where(User.id == world["users"]["seller"][0]).values(**values))
        future = pool.submit(
            client.post,
            f"{BASE}/{oid}/ship",
            headers=headers,
            json={"tracking_number": "SHOULD-NOT-SHIP"},
        )
        try:
            assert ready.wait(5)
            wait_for_locks(world["engine"], pids)
            writer.commit()
        finally:
            writer.rollback()
        response = future.result(timeout=12)
    assert response.status_code == 403
    with Session(world["engine"]) as session:
        order = session.get(Order, oid)
        assert (order.status, order.tracking_number) == ("Paid", None)
    denials = [
        r
        for r in audit
        if r["event"] == "authorization" and r["action"] == "order.ship" and r["decision"] == "deny"
    ]
    assert len(denials) == 1
    if change != "role":
        assert (denials[0]["policy"], denials[0]["reason"]) == ("account", "session_revoked")
    else:
        assert denials[0]["policy"] == "RBAC"
    assert denials[0]["request_id"] == response.headers["X-Request-ID"]
    assert not shipping_events(audit) and "session_version" not in json.dumps(audit)


@pytest.mark.parametrize("change", ["Failed", "Shipped", "Delivered", "owner"])
def test_shipping_rechecks_committed_order_state_or_owner(world, audit, monkeypatch, change):
    client, headers = client_for(world, "seller")
    ready, pids = Event(), []
    original = seller_order_routes._lock_order

    def observed(session, order_id):
        session.execute(text("SET LOCAL statement_timeout = '10s'"))
        pids.append(session.scalar(text("SELECT pg_backend_pid()")))
        ready.set()
        return original(session, order_id)

    monkeypatch.setattr(seller_order_routes, "_lock_order", observed)
    oid = world["orders"]["Paid"]
    values = (
        {"seller_id": world["users"]["other"][0]}
        if change == "owner"
        else {
            "status": change,
            "tracking_number": "COMMITTED-FIRST" if change in {"Shipped", "Delivered"} else None,
        }
    )
    with Session(world["engine"]) as writer, ThreadPoolExecutor(max_workers=1) as pool:
        writer.execute(update(Order).where(Order.id == oid).values(**values))
        future = pool.submit(
            client.post,
            f"{BASE}/{oid}/ship",
            headers=headers,
            json={"tracking_number": "OVERWRITE"},
        )
        try:
            assert ready.wait(5)
            wait_for_locks(world["engine"], pids)
            writer.commit()
        finally:
            writer.rollback()
        response = future.result(timeout=12)
    assert response.status_code == 403
    with Session(world["engine"]) as session:
        order = session.get(Order, oid)
        assert (order.status, order.tracking_number) == (
            "Paid" if change == "owner" else change,
            "COMMITTED-FIRST" if change in {"Shipped", "Delivered"} else None,
        )
    denials = [
        r
        for r in audit
        if r["event"] == "authorization" and r["action"] == "order.ship" and r["decision"] == "deny"
    ]
    assert len(denials) == 1 and denials[0]["policy"] == ("P1" if change == "owner" else "P4")
    assert denials[0]["request_id"] == response.headers["X-Request-ID"]
    assert not shipping_events(audit)
