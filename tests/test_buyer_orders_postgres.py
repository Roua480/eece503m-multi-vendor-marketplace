"""Buyer delivery lock waits on dedicated PostgreSQL using fixture orders."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from marketplace import auth, buyer_order_routes
from marketplace.models import Order, User, db
from tests.test_buyer_orders import BASE
from tests.test_product_api_postgres import client_for, wait_for_locks
from tests.test_product_api_postgres import world as world
from tests.test_seller_orders import make_order

pytestmark = pytest.mark.postgres


@pytest.fixture
def shipment(world):
    app = world["app"]
    app.extensions.pop("checkout_ports", None)
    with app.app_context():
        order = make_order(
            db.session,
            world["users"]["buyer"][0],
            world["users"]["seller"][0],
            world["products"][0],
            status="Shipped",
        )
        db.session.commit()
        return order.id


@pytest.fixture
def audit(world):
    records = []

    class Recorder:
        def info(self, value):
            record = json.loads(value)
            if record["event"] == "order_state_change":
                with Session(world["engine"]) as reader:
                    order = reader.get(Order, record["resource_id"])
                    assert (order.status, order.tracking_number) == (
                        "Delivered",
                        "PREVIOUS-TRACKING",
                    )
            records.append(record)

    world["app"].extensions["audit_logger"] = Recorder()
    return records


def watch_lock(monkeypatch, name, signal):
    original = getattr(buyer_order_routes, name)
    pids = []

    def observed(session, resource_id):
        session.execute(text("SET LOCAL statement_timeout = '10s'"))
        pids.append(session.scalar(text("SELECT pg_backend_pid()")))
        signal()
        return original(session, resource_id)

    monkeypatch.setattr(buyer_order_routes, name, observed)
    return pids


def delivery_events(records):
    return [record for record in records if record["event"] == "order_state_change"]


def assert_final_denial(records, response, policy, reason):
    assert response.status_code == 403
    decisions = [
        record
        for record in records
        if record["event"] == "authorization"
        and record["action"] == "order.deliver"
        and record["request_id"] == response.headers["X-Request-ID"]
    ]
    assert [record["decision"] for record in decisions] == ["allow", "deny"]
    assert (decisions[-1]["policy"], decisions[-1]["reason"]) == (policy, reason)


def test_concurrent_delivery_commits_once_and_audits_once(world, shipment, audit, monkeypatch):
    prepared = [client_for(world, "buyer") for _ in range(2)]
    start = Barrier(3, timeout=5)
    pids = watch_lock(monkeypatch, "_lock_order", start.wait)
    engine = world["engine"]
    with Session(engine) as blocker, ThreadPoolExecutor(max_workers=2) as pool:
        blocker.scalar(select(Order).where(Order.id == shipment).with_for_update())
        futures = [
            pool.submit(client.post, f"{BASE}/{shipment}/deliver", headers=headers)
            for client, headers in prepared
        ]
        try:
            start.wait()
            wait_for_locks(engine, pids)
        finally:
            blocker.rollback()
        responses = [future.result(timeout=12) for future in futures]

    assert sorted(response.status_code for response in responses) == [200, 403]
    winner = next(response for response in responses if response.status_code == 200)
    loser = next(response for response in responses if response.status_code == 403)
    assert winner.json["order"]["status"] == "Delivered"
    assert (winner.json["order"]["tracking_number"], winner.json["order"]["total_cents"]) == (
        "PREVIOUS-TRACKING",
        2500,
    )
    assert_final_denial(audit, loser, "P4", "policy_denied")
    with Session(engine) as reader:
        order = reader.get(Order, shipment)
        assert (order.status, order.tracking_number, order.total_cents) == (
            "Delivered",
            "PREVIOUS-TRACKING",
            2500,
        )
    (event,) = delivery_events(audit)
    assert event["actor_id"] == world["users"]["buyer"][0]
    assert event["resource_id"] == shipment
    assert (event["action"], event["from_state"], event["to_state"]) == (
        "order.deliver",
        "Shipped",
        "Delivered",
    )
    assert event["request_id"] == winner.headers["X-Request-ID"]
    assert "PREVIOUS-TRACKING" not in json.dumps(audit)
    assert "PRIVATE SHIPPING ADDRESS" not in json.dumps(audit)


@pytest.mark.parametrize(
    "change,policy,reason",
    [
        ("revocation", "account", "session_invalid"),
        ("suspension", "account", "suspended"),
        ("role", "RBAC", "role_not_permitted"),
    ],
)
def test_delivery_rechecks_actor_after_lock_wait(
    world, shipment, audit, monkeypatch, change, policy, reason
):
    client, headers = client_for(world, "buyer")
    ready = Event()
    engine = world["engine"]
    pids = watch_lock(monkeypatch, "_lock_actor", ready.set)
    values = {
        "revocation": {"session_version": 2},
        "suspension": {"suspended": True, "session_version": 2},
        "role": {"is_buyer": False, "is_admin": True},
    }[change]
    with Session(engine) as writer, ThreadPoolExecutor(max_workers=1) as pool:
        writer.execute(update(User).where(User.id == world["users"]["buyer"][0]).values(**values))
        future = pool.submit(client.post, f"{BASE}/{shipment}/deliver", headers=headers)
        try:
            assert ready.wait(5)
            wait_for_locks(engine, pids)
            writer.commit()
        finally:
            writer.rollback()
        response = future.result(timeout=12)
    assert_final_denial(audit, response, policy, reason)
    with Session(engine) as reader:
        assert reader.get(Order, shipment).status == "Shipped"
    assert not delivery_events(audit)


@pytest.mark.parametrize("change", ["owner", "state", "expiry"])
def test_delivery_rechecks_order_and_expiry_after_order_lock_wait(
    world, shipment, audit, monkeypatch, change
):
    clock = [auth.session_now()]
    monkeypatch.setattr(auth, "session_now", lambda: clock[0])
    client, headers = client_for(world, "buyer")
    ready = Event()
    engine = world["engine"]
    pids = watch_lock(monkeypatch, "_lock_order", ready.set)
    stored_owner = world["users"]["buyer"][0]
    stored_state = "Shipped"
    with Session(engine) as writer, ThreadPoolExecutor(max_workers=1) as pool:
        if change == "owner":
            stored_owner = world["users"]["other"][0]
            writer.execute(update(Order).where(Order.id == shipment).values(buyer_id=stored_owner))
        elif change == "state":
            stored_state = "Delivered"
            writer.execute(update(Order).where(Order.id == shipment).values(status=stored_state))
        else:
            writer.scalar(select(Order).where(Order.id == shipment).with_for_update())
        future = pool.submit(client.post, f"{BASE}/{shipment}/deliver", headers=headers)
        try:
            assert ready.wait(5)
            wait_for_locks(engine, pids)
            if change == "expiry":
                clock[0] += world["app"].config["AUTH_SESSION_MAX_AGE_SECONDS"]
            writer.commit()
        finally:
            writer.rollback()
        response = future.result(timeout=12)
    policy, reason = {
        "owner": ("P1", "policy_denied"),
        "state": ("P4", "policy_denied"),
        "expiry": ("account", "session_invalid"),
    }[change]
    assert_final_denial(audit, response, policy, reason)
    with Session(engine) as reader:
        order = reader.get(Order, shipment)
        assert (order.buyer_id, order.status, order.tracking_number) == (
            stored_owner,
            stored_state,
            "PREVIOUS-TRACKING",
        )
    assert not delivery_events(audit)
