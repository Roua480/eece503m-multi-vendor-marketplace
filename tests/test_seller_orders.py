"""Seller order handlers with fixture orders; no gateway or checkout fake is involved."""

import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml
from sqlalchemy import event, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from marketplace import seller_order_routes
from marketplace.models import Order, OrderItem, Product, User, db
from tests.conftest import csrf, login

BASE = "/api/seller/orders"
TRACKING = "PRIVATE-CARRIER-TRACKING-123"
ORDER_FIELDS = {
    "id",
    "buyer_id",
    "seller_id",
    "status",
    "shipping_address",
    "subtotal_cents",
    "discount_cents",
    "total_cents",
    "currency",
    "coupon_id",
    "tracking_number",
    "created_at",
    "items",
}
ITEM_FIELDS = {"product_id", "name", "quantity", "unit_price_cents"}
OPERATIONS = [("GET", ""), ("GET", "/{id}"), ("POST", "/{id}/ship")]


def make_order(session, buyer_id, seller_id, product_id, *, status="Paid", order_id=None):
    """A persisted historical fixture, not evidence that a payment occurred."""
    order = Order(
        buyer_id=buyer_id,
        seller_id=seller_id,
        status=status,
        shipping_address="PRIVATE SHIPPING ADDRESS",
        subtotal_cents=2500,
        discount_cents=0,
        total_cents=2500,
        tracking_number="PREVIOUS-TRACKING" if status in {"Shipped", "Delivered"} else None,
    )
    if order_id is not None:
        order.id = order_id
    session.add(order)
    session.flush()
    session.add(
        OrderItem(
            order_id=order.id,
            product_id=product_id,
            name="Historical notebook",
            quantity=2,
            unit_price_cents=1250,
        )
    )
    return order


@pytest.fixture
def orders(app):
    with app.app_context():
        users = {user.seed_key: user.id for user in db.session.scalars(select(User))}
        products = {p.name: p.id for p in db.session.scalars(select(Product))}
        result = {"users": users, "product": products["Demo Notebook"]}
        for state in ("Paid", "Failed", "Shipped", "Delivered"):
            result[state] = make_order(
                db.session, users["buyer"], users["seller"], result["product"], status=state
            ).id
        result["other"] = make_order(
            db.session, users["buyer"], users["unverified"], products["Private Draft"]
        ).id
        db.session.commit()
        return result


@pytest.fixture
def audit(app):
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    return records


def ship(client, order_id, tracking=TRACKING):
    return client.post(
        f"{BASE}/{order_id}/ship", json={"tracking_number": tracking}, headers=csrf(client)
    )


def stored(app, order_id):
    with app.app_context():
        order = db.session.get(Order, order_id)
        return order.status, order.tracking_number


def changes(records):
    return [r for r in records if r["event"] == "order_state_change"]


def test_list_returns_only_own_orders_in_id_order_without_changing_state(app, client, orders):
    login(client, "seller")
    expected = sorted(orders[state] for state in ("Paid", "Failed", "Shipped", "Delivered"))
    response = client.get(BASE + f"?seller_id={orders['users']['unverified']}&status=Paid")
    assert response.status_code == 200 and set(response.json) == {"items", "next_after"}
    assert [order["id"] for order in response.json["items"]] == expected
    assert {order["status"] for order in response.json["items"]} == {
        "Paid",
        "Failed",
        "Shipped",
        "Delivered",
    }
    for order in response.json["items"]:
        assert set(order) == ORDER_FIELDS and order["seller_id"] == orders["users"]["seller"]
        assert set(order["items"][0]) == ITEM_FIELDS
        assert datetime.fromisoformat(order["created_at"]).utcoffset() == timedelta(0)
        assert stored(app, order["id"])[0] == order["status"]


def test_owner_filter_and_limit_apply_before_order_materialization(app, client, orders):
    own_ids = [str(uuid.UUID(int=i + 1)) for i in range(104)]
    with app.app_context():
        for pid in own_ids:
            make_order(
                db.session,
                orders["users"]["buyer"],
                orders["users"]["seller"],
                orders["product"],
                order_id=pid,
            )
        make_order(
            db.session,
            orders["users"]["buyer"],
            orders["users"]["unverified"],
            orders["product"],
            order_id=str(uuid.UUID(int=0)),
        )
        db.session.commit()
    login(client, "seller")
    loaded = []

    def observe(session, instance):
        if isinstance(instance, Order):
            loaded.append(instance.seller_id)

    event.listen(Session, "loaded_as_persistent", observe)
    try:
        refused = client.get(BASE + f"?seller_id={orders['users']['unverified']}&limit=1000")
        assert refused.status_code == 422 and loaded == []  # Cannot raise the 100 cap.
        response = client.get(BASE + f"?seller_id={orders['users']['unverified']}")
    finally:
        event.remove(Session, "loaded_as_persistent", observe)
    assert response.status_code == 200 and response.json["next_after"] == own_ids[99]
    assert [order["id"] for order in response.json["items"]] == own_ids[:100]
    assert len(loaded) == 100 and set(loaded) == {orders["users"]["seller"]}
    other = app.test_client()
    login(other, "unverified")
    assert {o["seller_id"] for o in other.get(BASE).json["items"]} == {
        orders["users"]["unverified"]
    }


@pytest.mark.parametrize("state", ["Paid", "Failed", "Shipped", "Delivered"])
def test_detail_uses_shared_contract_and_historical_snapshots(app, client, orders, audit, state):
    login(client, "seller")
    before = stored(app, orders[state])
    with app.app_context():
        product = db.session.get(Product, orders["product"])
        product.name, product.price_cents = "Current product name", 9999
        db.session.commit()
    response = client.get(f"{BASE}/{orders[state]}")
    assert response.status_code == 200 and set(response.json) == {"order"}
    order = response.json["order"]
    assert set(order) == ORDER_FIELDS
    assert order["items"] == [
        {
            "product_id": orders["product"],
            "name": "Historical notebook",
            "quantity": 2,
            "unit_price_cents": 1250,
        }
    ]
    assert stored(app, orders[state]) == before
    assert not changes(audit)


@pytest.mark.parametrize("method,suffix", OPERATIONS)
@pytest.mark.parametrize("account", [None, "buyer", "finance", "admin"])
def test_routes_require_authenticated_seller(client, orders, method, suffix, account):
    if account:
        login(client, account)
    response = client.open(
        BASE + suffix.format(id=orders["Paid"]),
        method=method,
        headers=csrf(client),
        json={"tracking_number": TRACKING},
    )
    assert response.status_code == (403 if account else 401)


@pytest.mark.parametrize("method,suffix", OPERATIONS[1:])
def test_missing_and_cross_seller_orders_have_same_generic_error(client, orders, method, suffix):
    login(client, "seller")
    responses = [
        client.open(
            BASE + suffix.format(id=oid),
            method=method,
            headers=csrf(client),
            json={"tracking_number": TRACKING},
        )
        for oid in [orders["other"], str(uuid.uuid4()), "' OR 1=1 --"]
    ]
    assert [r.status_code for r in responses] == [403, 403, 403]
    assert {r.json["error"]["message"] for r in responses} == {"This action is not permitted."}
    assert {r.json["error"]["code"] for r in responses} == {"forbidden"}


@pytest.mark.parametrize("method,suffix", OPERATIONS)
@pytest.mark.parametrize("revocation", ["suspension", "session", "role"])
def test_revocation_applies_to_existing_session(app, client, orders, method, suffix, revocation):
    actor = login(client, "seller")
    headers = csrf(client)
    with app.app_context():
        user = db.session.get(User, actor["id"])
        if revocation == "role":
            user.is_seller = user.seller_verified = False
        else:
            user.session_version += 1
            user.suspended = revocation == "suspension"
        db.session.commit()
    response = client.open(
        BASE + suffix.format(id=orders["Paid"]),
        method=method,
        json={"tracking_number": TRACKING},
        headers=headers,
    )
    assert response.status_code == (403 if revocation == "role" else 401)
    assert stored(app, orders["Paid"]) == ("Paid", None)


def test_shipping_requires_csrf(app, client, orders, audit):
    login(client, "seller")
    response = client.post(f"{BASE}/{orders['Paid']}/ship", json={"tracking_number": TRACKING})
    assert response.status_code == 400 and response.json["error"]["code"] == "csrf_failed"
    assert stored(app, orders["Paid"]) == ("Paid", None) and not changes(audit)


@pytest.mark.parametrize(
    "state,status", [("Paid", 200), ("Failed", 403), ("Shipped", 403), ("Delivered", 403)]
)
def test_shipping_permits_only_paid_orders(app, client, orders, audit, state, status):
    login(client, "seller")
    before = stored(app, orders[state])
    response = ship(client, orders[state])
    assert response.status_code == status
    assert stored(app, orders[state]) == (("Shipped", TRACKING) if status == 200 else before)
    assert len(changes(audit)) == (1 if status == 200 else 0)


@pytest.mark.parametrize(
    "tracking", ["X", "A" * 120, "  Carrier 123  ", "<script>x</script> ' OR 1=1 --"]
)
def test_tracking_boundaries_and_repeated_shipping(app, client, orders, audit, tracking):
    login(client, "seller")
    response = ship(client, orders["Paid"], tracking)
    assert response.status_code == 200
    assert response.json["order"]["tracking_number"] == tracking.strip()
    assert ship(client, orders["Paid"], "OVERWRITE").status_code == 403
    assert stored(app, orders["Paid"]) == ("Shipped", tracking.strip())
    assert len(changes(audit)) == 1


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        True,
        1,
        "text",
        {},
        {"tracking_number": None},
        {"tracking_number": True},
        {"tracking_number": 1},
        {"tracking_number": []},
        {"tracking_number": {}},
        {"tracking_number": ""},
        {"tracking_number": " \t\n "},
        {"tracking_number": "A" * 121},
        {"tracking_number": "\x00X"},
        {"tracking_number": "\ud800"},
    ],
)
def test_shipping_rejects_invalid_shapes_types_and_tracking(app, client, orders, audit, payload):
    login(client, "seller")
    response = client.post(
        f"{BASE}/{orders['Paid']}/ship",
        data=json.dumps(payload),
        content_type="application/json",
        headers=csrf(client),
    )
    assert response.status_code == 422 and response.json["error"]["code"] == "validation_error"
    assert stored(app, orders["Paid"]) == ("Paid", None) and not changes(audit)


@pytest.mark.parametrize(
    "field",
    ["status", "seller_id", "buyer_id", "id", "shipping_address", "items", "total_cents", "role"],
)
def test_shipping_rejects_extra_client_controlled_fields(app, client, orders, field):
    login(client, "seller")
    response = client.post(
        f"{BASE}/{orders['Paid']}/ship",
        json={"tracking_number": TRACKING, field: "forged"},
        headers=csrf(client),
    )
    assert response.status_code == 422
    assert stored(app, orders["Paid"]) == ("Paid", None)


@pytest.mark.parametrize(
    "raw,content_type,status",
    [
        ("{", "application/json", 400),
        ("", "application/json", 400),
        ("tracking_number=x", "text/plain", 415),
        ('{"tracking_number":"' + "x" * 65536 + '"}', "application/json", 413),
    ],
    ids=["malformed", "empty", "wrong-content-type", "oversized"],
)
def test_transport_errors_are_safe(app, client, orders, raw, content_type, status):
    login(client, "seller")
    response = client.post(
        f"{BASE}/{orders['Paid']}/ship", data=raw, content_type=content_type, headers=csrf(client)
    )
    assert response.status_code == status and response.json["error"]["request_id"]
    assert stored(app, orders["Paid"]) == ("Paid", None)


@pytest.mark.parametrize(
    "change", ["actor_missing", "session", "suspension", "role", "owner", "state", "order_missing"]
)
def test_locked_recheck_denies_and_audits_current_state(
    app, client, orders, audit, monkeypatch, change
):
    actor = login(client, "seller")
    oid = orders["Paid"]
    original_actor, original_order = (
        seller_order_routes._lock_actor,
        seller_order_routes._lock_order,
    )

    def actor_after_gate(session, actor_id):
        if change == "actor_missing":
            return None
        values = {
            "session": {"session_version": 2},
            "suspension": {"suspended": True},
            "role": {"is_seller": False, "seller_verified": False},
        }.get(change)
        if values:
            session.execute(
                update(User)
                .where(User.id == actor_id)
                .values(**values)
                .execution_options(synchronize_session=False)
            )
        return original_actor(session, actor_id)

    def order_after_gate(session, order_id):
        if change == "order_missing":
            return None
        values = {
            "owner": {"seller_id": orders["users"]["unverified"]},
            "state": {"status": "Failed"},
        }.get(change)
        if values:
            session.execute(
                update(Order)
                .where(Order.id == order_id)
                .values(**values)
                .execution_options(synchronize_session=False)
            )
        return original_order(session, order_id)

    monkeypatch.setattr(seller_order_routes, "_lock_actor", actor_after_gate)
    monkeypatch.setattr(seller_order_routes, "_lock_order", order_after_gate)
    response = ship(client, oid)
    assert response.status_code == 403 and stored(app, oid) == ("Paid", None)
    denials = [
        r
        for r in audit
        if r["event"] == "authorization" and r["action"] == "order.ship" and r["decision"] == "deny"
    ]
    assert len(denials) == 1 and denials[0]["actor_id"] == actor["id"]
    assert denials[0]["request_id"] == response.headers["X-Request-ID"]
    if change in {"actor_missing", "session"}:
        assert (denials[0]["policy"], denials[0]["reason"]) == (
            "account",
            "actor_missing" if change == "actor_missing" else "session_revoked",
        )
        assert denials[0]["resource_id"] == oid
    assert not changes(audit)
    assert "session_version" not in json.dumps(audit) and TRACKING not in json.dumps(audit)


def test_unverified_seller_can_ship_own_paid_order(app, client, orders):
    login(client, "unverified")
    assert ship(client, orders["other"]).status_code == 200
    assert stored(app, orders["other"]) == ("Shipped", TRACKING)


def test_success_is_audited_after_commit_with_no_private_text(
    app, client, orders, audit, monkeypatch
):
    login(client, "seller")
    original = seller_order_routes.order_state_change

    def persisted_event(**fields):
        with Session(db.engine) as reader:
            order = reader.get(Order, fields["order_id"])
            assert (order.status, order.tracking_number) == ("Shipped", TRACKING)
        original(**fields)

    monkeypatch.setattr(seller_order_routes, "order_state_change", persisted_event)
    response = ship(client, orders["Paid"])
    assert response.status_code == 200 and len(changes(audit)) == 1
    event = changes(audit)[0]
    assert (event["action"], event["from_state"], event["to_state"], event["resource_id"]) == (
        "order.ship",
        "Paid",
        "Shipped",
        orders["Paid"],
    )
    assert event["request_id"] == response.headers["X-Request-ID"]
    assert TRACKING not in json.dumps(audit) and "PRIVATE SHIPPING ADDRESS" not in json.dumps(audit)
    assert response.json["order"]["items"][0]["name"] == "Historical notebook"
    assert response.json["order"]["total_cents"] == 2500


def test_commit_failure_rolls_back_shipping_without_success_event(
    app, client, orders, audit, monkeypatch
):
    login(client, "seller")

    def fail_commit(session):
        raise SQLAlchemyError("Secret internal database exception text")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = ship(client, orders["Paid"])
    assert response.status_code == 500 and "Secret" not in response.text
    assert stored(app, orders["Paid"]) == ("Paid", None) and not changes(audit)


def test_conditional_write_refuses_a_state_change_after_authorization(
    app, client, orders, audit, monkeypatch
):
    login(client, "seller")
    original = seller_order_routes.authorize

    def state_changed(actor, action, context):
        decision = original(actor, action, context)
        db.session.execute(
            update(Order)
            .where(Order.id == orders["Paid"])
            .values(status="Failed")
            .execution_options(synchronize_session=False)
        )
        return decision

    monkeypatch.setattr(seller_order_routes, "authorize", state_changed)
    response = ship(client, orders["Paid"])
    assert response.status_code == 409 and response.json["error"]["code"] == "conflict"
    assert stored(app, orders["Paid"]) == ("Paid", None) and not changes(audit)


def test_audit_failure_does_not_retry_or_undo_committed_shipping(app, client, orders, monkeypatch):
    login(client, "seller")

    def broken_audit(**fields):
        raise RuntimeError("test audit sink failure")

    monkeypatch.setattr(seller_order_routes, "order_state_change", broken_audit)
    assert ship(client, orders["Paid"]).status_code == 200
    assert ship(client, orders["Paid"], "SECOND").status_code == 403
    assert stored(app, orders["Paid"]) == ("Shipped", TRACKING)


def test_real_seller_shipping_then_buyer_delivery(app, client, orders, audit):
    buyer = app.test_client()
    login(buyer)
    path = f"/api/buyer/orders/{orders['Paid']}/deliver"
    assert buyer.post(path, headers=csrf(buyer)).status_code == 403
    login(client, "seller")
    assert ship(client, orders["Paid"]).status_code == 200
    assert stored(app, orders["Paid"]) == ("Shipped", TRACKING)
    assert ship(client, orders["Paid"], "REPLACEMENT").status_code == 403
    response = buyer.post(path, headers=csrf(buyer))
    assert response.status_code == 200 and response.json["order"]["status"] == "Delivered"
    assert buyer.post(path, headers=csrf(buyer)).status_code == 403
    assert stored(app, orders["Paid"]) == ("Delivered", TRACKING)
    assert [(event["from_state"], event["to_state"]) for event in changes(audit)] == [
        ("Paid", "Shipped"),
        ("Shipped", "Delivered"),
    ]
    assert client.get("/seller/orders").status_code == 200


def test_seller_order_api_and_page_statuses_are_implemented():
    spec = yaml.safe_load(Path("docs/openapi.yaml").read_text(encoding="utf-8"))
    for path in [BASE, BASE + "/{order_id}", BASE + "/{order_id}/ship"]:
        for operation in spec["paths"][path].values():
            assert operation["x-status"] == "implemented" and "501" not in operation["responses"]
    operation = spec["paths"]["/seller/orders"]["get"]
    assert operation["x-status"] == "implemented" and "501" not in operation["responses"]
