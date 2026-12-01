"""Buyer HTTP handlers and rendered page backed by historical order fixtures."""

import json
import re
from datetime import datetime, timedelta
from html import escape
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from marketplace import buyer_order_routes
from marketplace.models import Order, OrderItem, Payment, Product, User, db
from marketplace.policy import POLICIES
from tests.conftest import csrf, login
from tests.test_seller_orders import ITEM_FIELDS, ORDER_FIELDS, make_order, stored

BASE = "/api/buyer/orders"
STATES = ("Paid", "Failed", "Shipped", "Delivered")


@pytest.fixture
def orders(app):
    with app.app_context():
        users = {user.seed_key: user.id for user in db.session.scalars(select(User))}
        product_id = db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))
        result = {"buyer": users["buyer"], "other": users["unverified"], "product": product_id}
        for state in STATES:
            order = make_order(
                db.session, users["buyer"], users["seller"], product_id, status=state
            )
            result[state] = order.id
        result["foreign"] = make_order(
            db.session, users["unverified"], users["seller"], product_id, status="Shipped"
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


def deliver(client, order_id, **kwargs):
    return client.post(f"{BASE}/{order_id}/deliver", headers=csrf(client), **kwargs)


@pytest.mark.parametrize("account,expected", [(None, 401), ("finance", 403), ("admin", 403)])
def test_buyer_routes_require_buyer_authentication(client, orders, account, expected):
    if account:
        login(client, account)
    for path in ("/orders", BASE, f"{BASE}/{orders['Shipped']}"):
        assert client.get(path).status_code == expected
    assert deliver(client, orders["Shipped"]).status_code == expected


def test_history_returns_owned_orders_in_id_order_with_contract_fields(app, client, orders):
    login(client)
    response = client.get(BASE, query_string={"buyer_id": orders["other"], "status": "Paid"})
    assert response.status_code == 200 and set(response.json) == {"items", "next_after"}
    items = response.json["items"]
    assert [order["id"] for order in items] == sorted(orders[state] for state in STATES)
    assert {order["status"] for order in items} == set(STATES)
    for order in items:
        assert set(order) == ORDER_FIELDS
        assert order["buyer_id"] == orders["buyer"]
        assert set(order["items"][0]) == ITEM_FIELDS
        assert datetime.fromisoformat(order["created_at"]).utcoffset() == timedelta(0)
        assert stored(app, order["id"])[0] == order["status"]

    seller = app.test_client()  # This dual-role account owns the products sold.
    login(seller, "seller")
    assert seller.get(BASE).json == {"items": [], "next_after": None}
    other = app.test_client()
    login(other, "unverified")
    assert [order["id"] for order in other.get(BASE).json["items"]] == [orders["foreign"]]
    assert deliver(other, orders["foreign"]).status_code == 200


def test_history_filters_before_materialization_and_caps_at_100(app, client, orders):
    own_ids = [str(UUID(int=i)) for i in range(1, 105)]
    with app.app_context():
        seller_id = db.session.get(Order, orders["Paid"]).seller_id
        for order_id in reversed(own_ids):
            make_order(db.session, orders["buyer"], seller_id, orders["product"], order_id=order_id)
        make_order(
            db.session, orders["other"], seller_id, orders["product"], order_id=str(UUID(int=0))
        )
        db.session.commit()

    loaded_ids = []

    def observe(session, instance):
        if isinstance(instance, Order):
            loaded_ids.append(instance.id)

    login(client)
    event.listen(Session, "loaded_as_persistent", observe)
    try:
        response = client.get(BASE)
        assert response.status_code == 200
        assert [order["id"] for order in response.json["items"]] == own_ids[:100]
        assert loaded_ids == own_ids[:100]
    finally:
        event.remove(Session, "loaded_as_persistent", observe)


def test_foreign_and_missing_orders_share_generic_p1_denial(app, client, orders, audit):
    login(client)
    order_ids = [orders["foreign"], str(uuid4())]
    errors = []
    loaded_ids = []

    def observe(session, instance):
        if isinstance(instance, Order):
            loaded_ids.append(instance.id)

    event.listen(Session, "loaded_as_persistent", observe)
    try:
        for order_id in order_ids:
            url = f"{BASE}/{order_id}"
            query = {"buyer_id": orders["other"], "role": "Admin"}
            responses = [
                client.get(url, query_string=query),
                client.post(f"{url}/deliver", query_string=query, headers=csrf(client)),
            ]
            for response in responses:
                assert response.status_code == 403
                error = response.json["error"]
                assert error["request_id"] == response.headers["X-Request-ID"]
                errors.append({key: value for key, value in error.items() if key != "request_id"})
    finally:
        event.remove(Session, "loaded_as_persistent", observe)
    assert loaded_ids == []
    assert errors == [{"code": "forbidden", "message": "This action is not permitted."}] * 4
    denials = [
        record
        for record in audit
        if record["event"] == "authorization"
        and record["action"] in {"order.view_buyer", "order.deliver"}
    ]
    assert [(record["policy"], record["decision"]) for record in denials] == [("P1", "deny")] * 4
    assert stored(app, orders["foreign"])[0] == "Shipped"


def test_detail_and_delivery_preserve_snapshots_and_exclude_payment_fields(app, client, orders):
    oid = orders["Shipped"]
    with app.app_context():
        product = db.session.get(Product, orders["product"])
        product.name = "Renamed listing"
        product.price_cents = 9900
        payment = Payment(
            order_id=oid, charge_id=str(uuid4()), status="Approved", amount_cents=2500
        )
        db.session.add(payment)
        db.session.commit()
        charge_id = payment.charge_id

    login(client)
    response = client.get(f"{BASE}/{oid}")
    assert response.status_code == 200 and set(response.json) == {"order"}
    order = response.json["order"]
    assert set(order) == ORDER_FIELDS and charge_id not in response.get_data(as_text=True)
    assert order["items"] == [
        {
            "product_id": orders["product"],
            "name": "Historical notebook",
            "quantity": 2,
            "unit_price_cents": 1250,
        }
    ]
    assert order["total_cents"] == 2500
    response = deliver(client, oid, json={})
    assert response.status_code == 200 and response.json == {
        "order": {**order, "status": "Delivered"}
    }
    with app.app_context():
        payment = db.session.scalar(select(Payment).where(Payment.order_id == oid))
        assert (payment.charge_id, payment.status, payment.amount_cents) == (
            charge_id,
            "Approved",
            2500,
        )


@pytest.mark.parametrize("state", ("Paid", "Failed", "Delivered"))
def test_delivery_refuses_skipped_or_repeated_transition(app, client, orders, audit, state):
    login(client)
    response = deliver(client, orders[state])
    assert response.status_code == 403 and stored(app, orders[state])[0] == state
    records = [record for record in audit if record.get("action") == "order.deliver"]
    assert [(record["policy"], record["decision"]) for record in records] == [("P4", "deny")]


def test_delivery_requires_valid_csrf(app, client, orders):
    login(client)
    url = f"{BASE}/{orders['Shipped']}/deliver"
    for headers in ({}, {"X-CSRFToken": "invalid"}):
        response = client.post(url, headers=headers)
        assert response.status_code == 400 and response.json["error"]["code"] == "csrf_failed"
    assert stored(app, orders["Shipped"])[0] == "Shipped"


@pytest.mark.parametrize("change", ["suspension", "revocation"])
def test_existing_buyer_session_is_rejected_after_account_change(app, client, orders, change):
    login(client)
    headers = csrf(client)
    with app.app_context():
        actor = db.session.get(User, orders["buyer"])
        actor.session_version += 1
        actor.suspended = change == "suspension"
        db.session.commit()
    for path in ("/orders", BASE, f"{BASE}/{orders['Shipped']}"):
        assert client.get(path).status_code == 401
    assert client.post(f"{BASE}/{orders['Shipped']}/deliver", headers=headers).status_code == 401
    assert stored(app, orders["Shipped"])[0] == "Shipped"


@pytest.mark.parametrize(
    "body,content_type,status",
    [
        ('{"status":"Delivered","tracking_number":"FORGED"}', "application/json", 422),
        ("[]", "application/json", 422),
        ("{", "application/json", 400),
        ("{}", "text/plain", 415),
        ("status=Delivered", "application/x-www-form-urlencoded", 415),
        (
            '--delivery\r\nContent-Disposition: form-data; name="status"\r\n\r\nDelivered\r\n--delivery--\r\n',
            "multipart/form-data; boundary=delivery",
            415,
        ),
        ("x" * 65537, "application/json", 413),
    ],
    ids=[
        "forged-fields",
        "wrong-shape",
        "malformed",
        "wrong-media-type",
        "form",
        "multipart",
        "oversized",
    ],
)
def test_delivery_rejects_uncontracted_body(app, client, orders, body, content_type, status):
    login(client)
    response = deliver(client, orders["Shipped"], data=body, content_type=content_type)
    assert response.status_code == status
    assert stored(app, orders["Shipped"]) == ("Shipped", "PREVIOUS-TRACKING")


@pytest.mark.parametrize("policy", ["P1", "P4"])
def test_locked_policy_error_denies_without_delivery(
    app, client, orders, audit, monkeypatch, policy
):
    original = POLICIES[policy]

    def fail_on_locked_check(user, action, context):
        allows = [record for record in audit if record.get("action") == "order.deliver"]
        if allows:
            raise RuntimeError("private policy failure")
        return original(user, action, context)

    monkeypatch.setitem(POLICIES, policy, fail_on_locked_check)
    login(client)
    response = deliver(client, orders["Shipped"])
    assert response.status_code == 403
    assert "private policy failure" not in response.get_data(as_text=True)
    assert stored(app, orders["Shipped"])[0] == "Shipped"
    events = [record for record in audit if record.get("action") == "order.deliver"]
    assert [record["decision"] for record in events] == ["allow", "deny"]
    assert (events[-1]["policy"], events[-1]["reason"]) == (policy, "policy_error")


def test_conditional_delivery_conflict_rolls_back(app, client, orders, audit, monkeypatch):
    original = buyer_order_routes.authorize

    def change_state_after_check(actor, action, context):
        decision = original(actor, action, context)
        db.session.execute(update(Order).where(Order.id == orders["Shipped"]).values(status="Paid"))
        return decision

    monkeypatch.setattr(buyer_order_routes, "authorize", change_state_after_check)
    login(client)
    response = deliver(client, orders["Shipped"])
    assert response.status_code == 409 and response.json["error"]["code"] == "conflict"
    assert stored(app, orders["Shipped"])[0] == "Shipped"
    assert not any(record["event"] == "order_state_change" for record in audit)


def test_delivery_commit_failure_rolls_back_without_success_audit(app, client, orders, audit):
    def fail_commit(session):
        raise SQLAlchemyError("private database failure")

    login(client)
    event.listen(Session, "before_commit", fail_commit)
    try:
        response = deliver(client, orders["Shipped"])
    finally:
        event.remove(Session, "before_commit", fail_commit)
    assert response.status_code == 500 and response.json["error"]["code"] == "internal_error"
    assert "private database failure" not in response.get_data(as_text=True)
    assert stored(app, orders["Shipped"])[0] == "Shipped"
    assert not any(record["event"] == "order_state_change" for record in audit)


def test_rendered_order_details_escape_stored_text_and_offer_shipped_delivery(app, client, orders):
    oid = orders["Shipped"]
    fields = (
        '<script>alert("item")</script>',
        'Building  12\nUnit  4 <img src=x onerror="address()">',
        'Carrier  A\nTracking  9 <svg onload="tracking()">',
    )
    with app.app_context():
        order = db.session.get(Order, oid)
        order.shipping_address, order.tracking_number = fields[1:]
        item = db.session.scalar(select(OrderItem).where(OrderItem.order_id == oid))
        item.name = fields[0]
        db.session.commit()
    login(client)
    response = client.get("/orders")
    html = response.get_data(as_text=True)
    assert response.status_code == 200 and response.mimetype == "text/html"
    assert response.headers["Cache-Control"] == "no-store"
    escaped_fields = [escape(field).replace("&quot;", "&#34;") for field in fields]
    for field, escaped in zip(fields, escaped_fields, strict=True):
        assert field not in html
        assert escaped in html
    for escaped in escaped_fields[1:]:
        assert f'<dd class="order-text">{escaped}</dd>' in html
    css = client.get("/assets/site.css")
    assert css.status_code == 200
    assert re.search(
        r"\.buyer-orders\s+\.order-text\s*\{[^}]*white-space:\s*pre-wrap\s*;",
        css.get_data(as_text=True),
    )
    assert "Order details" in html and "Tracking number" in html and "$25.00 USD" in html
    assert "<dd>Approved</dd>" in html and "<dd>Declined</dd>" in html
    assert orders["foreign"] not in html
    assert html.count("data-delivery-url=") == 1
    assert f'data-delivery-url="{BASE}/{oid}/deliver"' in html
    assert 'name="csrf-token"' in html and "/assets/buyer-orders.js" in html
    assert client.get("/assets/buyer-orders.js").mimetype == "text/javascript"
    # Submit the exact CSRF token exposed to the browser controller by the page.
    token = html.split('name="csrf-token" content="', 1)[1].split('"', 1)[0]
    assert client.post(f"{BASE}/{oid}/deliver", headers={"X-CSRFToken": token}).status_code == 200
    refreshed = client.get("/orders").get_data(as_text=True)
    assert "data-delivery-url=" not in refreshed
    assert "Delivered" in refreshed


def test_orders_page_handles_empty_history_and_safe_load_error(client, monkeypatch):
    login(client)
    response = client.get("/orders")
    assert response.status_code == 200 and b"You have no orders yet." in response.data

    def fail_history(*args):
        raise SQLAlchemyError("private database failure")

    monkeypatch.setattr(buyer_order_routes, "_history", fail_history)
    response = client.get("/orders")
    assert response.status_code == 500 and b"Your orders could not be loaded." in response.data
    assert b"private database failure" not in response.data
