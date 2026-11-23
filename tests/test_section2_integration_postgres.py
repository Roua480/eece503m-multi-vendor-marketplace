"""Actual Seller mutations waiting on PostgreSQL locks at session-expiry boundary."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from marketplace import auth, product_routes, seller_order_routes
from marketplace.models import Order, Product, db
from tests.test_product_api_postgres import client_for, wait_for_locks
from tests.test_product_api_postgres import world as world
from tests.test_seller_orders import make_order

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize("target", ["product", "shipping"])
@pytest.mark.parametrize("expired", [False, True], ids=["just-valid", "expired"])
def test_real_seller_lock_wait_rechecks_absolute_session_lifetime(
    world, monkeypatch, target, expired
):
    app = world["app"]
    app.extensions.pop("checkout_ports", None)  # No checkout or gateway used.
    clock = [auth.session_now()]
    monkeypatch.setattr(auth, "session_now", lambda: clock[0])
    client, headers = client_for(world, "seller")
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    with app.app_context():
        if target == "product":
            model, resource_id = Product, world["products"][1]
            module = product_routes
            path, payload, action = (
                f"/api/seller/products/{resource_id}/publish",
                None,
                "product.publish",
            )
        else:
            order = make_order(
                db.session,
                world["users"]["buyer"][0],
                world["users"]["seller"][0],
                world["products"][0],
            )
            db.session.commit()
            model, resource_id = Order, order.id
            module = seller_order_routes
            path, payload, action = (
                f"/api/seller/orders/{resource_id}/ship",
                {"tracking_number": "EXPIRY-TEST"},
                "order.ship",
            )

    original = module._lock_actor
    ready, pids = Event(), []

    def observed(session, actor_id):
        session.execute(text("SET LOCAL statement_timeout = '10s'"))
        pids.append(session.scalar(text("SELECT pg_backend_pid()")))
        ready.set()
        return original(session, actor_id)

    monkeypatch.setattr(module, "_lock_actor", observed)
    with Session(world["engine"]) as blocker, ThreadPoolExecutor(max_workers=1) as pool:
        blocker.scalar(select(model).where(model.id == resource_id).with_for_update())
        future = pool.submit(client.post, path, json=payload, headers=headers)
        try:
            assert ready.wait(5)
            wait_for_locks(world["engine"], pids)  # Confirm a real lock wait, not a sleep.
            clock[0] += app.config["AUTH_SESSION_MAX_AGE_SECONDS"] - (0 if expired else 1)
        finally:
            blocker.rollback()
        response = future.result(timeout=12)

    assert response.status_code == (403 if expired else 200)
    rows = [r for r in records if r.get("action") == action and r["event"] == "authorization"]
    assert rows[0]["decision"] == "allow"  # Initial gate was valid before the wait.
    if expired:
        assert (rows[-1]["decision"], rows[-1]["policy"], rows[-1]["reason"]) == (
            "deny",
            "account",
            "session_invalid",
        )
        assert rows[-1]["request_id"] == response.headers["X-Request-ID"]
        assert not any(r["event"] in {"product_published", "order_state_change"} for r in records)
    with Session(world["engine"]) as reader:
        resource = reader.get(model, resource_id)
        assert resource.status == (
            ("Draft" if expired else "Published")
            if target == "product"
            else ("Paid" if expired else "Shipped")
        )
        if target == "shipping" and expired:
            assert resource.tracking_number is None
