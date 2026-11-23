"""Real merged handlers under central policy, real stock/coupons, fake gateway only.

This is feature integration evidence, not live gateway/delivery or PG race evidence.
No feature handler or policy is replaced with a sentinel in this module.
"""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace.models import Coupon, Order, Product, User, db
from marketplace.policy import POLICIES
from tests.checkout_fakes import FakeGateway, ports
from tests.conftest import csrf, login
from tests.test_accounts import bootstrap
from tests.test_checkout import body


@pytest.fixture
def integrated(app):
    records = []
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = ports(gateway)
    with app.app_context():
        engine = db.engine
        ids = {u.seed_key: u.id for u in db.session.scalars(select(User))}
        ids.update({p.name: p.id for p in db.session.scalars(select(Product))})

    class Recorder:
        def info(self, value):
            row = json.loads(value)
            # Observe from another connection: these events must follow commit.
            with Session(engine) as reader:
                if row["event"] in {"payment", "order_state_change"}:
                    order = reader.get(Order, row["resource_id"])
                    assert order is not None
                    if row["event"] == "order_state_change":
                        assert order.status == row["to_state"]
                elif row["event"] == "admin_operation" and row["decision"] == "allow":
                    actor = reader.get(User, row["actor_id"])
                    assert not actor.must_reset_credentials
                elif row["event"] == "coupon_created":
                    assert reader.get(Coupon, row["resource_id"]) is not None
            records.append(row)

    app.extensions["audit_logger"] = Recorder()
    return records, gateway, ids


def request(client, method, path, payload=None):
    return client.open(
        path,
        method=method,
        json=payload,
        headers=csrf(client) | {"X-Request-ID": "UNTRUSTED-CLIENT-CORRELATION"},
    )


def decision_for(records, response, policy, allowed):
    rows = [
        row
        for row in records
        if row["request_id"] == response.headers["X-Request-ID"] and row["event"] == "authorization"
    ]
    assert rows
    assert any(r["policy"] == policy and r["decision"] == allowed for r in rows)
    assert response.headers["X-Request-ID"] != "UNTRUSTED-CLIENT-CORRELATION"


def test_real_account_product_coupon_checkout_and_shipping_policy_audit_handoff(app, integrated):
    records, gateway, ids = integrated
    seller, admin, finance, buyer, stranger = [app.test_client() for _ in range(5)]
    login(seller, "unverified")
    created = request(
        seller,
        "POST",
        "/api/seller/products",
        {"name": "PRIVATE-PRODUCT-NAME", "description": "text", "price_cents": 1000, "stock": 3},
    )
    assert created.status_code == 201 and created.json["product"]["status"] == "Draft"
    product_id = created.json["product"]["id"]
    publish = f"/api/seller/products/{product_id}/publish"
    denied = request(seller, "POST", publish)
    assert denied.status_code == 403
    decision_for(records, denied, "P2", "deny")
    assert app.test_client().get(f"/api/products/{product_id}").status_code == 404
    assert bootstrap(admin).status_code == 200
    assert (
        request(admin, "POST", f"/api/admin/sellers/{ids['unverified']}/verify").status_code == 200
    )
    published = request(seller, "POST", publish)  # Existing session sees DB verification.
    assert published.status_code == 200
    decision_for(records, published, "P1+P2", "allow")
    self_purchase = request(seller, "POST", "/api/checkout", body(product_id))
    assert self_purchase.status_code == 403 and gateway.calls == 0
    decision_for(records, self_purchase, "P3", "deny")

    login(finance, "finance")
    now = datetime.now(UTC)
    coupon = request(
        finance,
        "POST",
        "/api/finance/coupons",
        {
            "code": "SECTION2-INTEGRATION",
            "type": "percentage",
            "value": 10,
            "valid_from": (now - timedelta(days=1)).isoformat(),
            "valid_until": (now + timedelta(days=1)).isoformat(),
            "max_uses": 10,
        },
    )
    assert coupon.status_code == 201
    admin_coupon = request(admin, "POST", "/api/finance/coupons", {"code": "FORGED"})
    finance_verify = request(finance, "POST", f"/api/admin/sellers/{ids['unverified']}/verify")
    for wrong_role in (admin_coupon, finance_verify):
        assert wrong_role.status_code == 403
        decision_for(records, wrong_role, "RBAC", "deny")
    login(buyer)
    payload = body(
        product_id, coupon_code="SECTION2-INTEGRATION", shipping_address="PRIVATE-ADDRESS"
    )
    preview = request(
        buyer,
        "POST",
        "/api/coupons/preview",
        {"items": payload["items"], "coupon_code": payload["coupon_code"]},
    )
    assert preview.status_code == 200 and preview.json["total_cents"] == 900
    paid = request(buyer, "POST", "/api/checkout", payload)
    assert paid.status_code == 201 and paid.json["order"]["status"] == "Paid"
    order_id = paid.json["order"]["id"]
    replay = request(buyer, "POST", "/api/checkout", payload)
    assert replay.status_code == 200 and replay.json["order"]["id"] == order_id
    assert gateway.calls == 1

    login(stranger, "seller")
    foreign = stranger.get(f"/api/seller/orders/{order_id}?seller_id={ids['unverified']}")
    assert foreign.status_code == 403
    decision_for(records, foreign, "P1", "deny")
    assert order_id not in {r["id"] for r in stranger.get("/api/seller/orders").json["items"]}
    assert order_id in {r["id"] for r in seller.get("/api/seller/orders").json["items"]}
    shipped = request(
        seller,
        "POST",
        f"/api/seller/orders/{order_id}/ship",
        {"tracking_number": "PRIVATE-TRACKING"},
    )
    assert shipped.status_code == 200 and shipped.json["order"]["status"] == "Shipped"
    decision_for(records, shipped, "P1+P4", "allow")
    repeated = request(
        seller, "POST", f"/api/seller/orders/{order_id}/ship", {"tracking_number": "OVERWRITE"}
    )
    assert repeated.status_code == 403
    decision_for(records, repeated, "P4", "deny")
    finance_rows = finance.get("/api/finance/payments").json["items"]
    payment = next(r for r in finance_rows if r["order_id"] == order_id)
    assert payment["amount_cents"] == 900 and "shipping_address" not in payment
    wrong_role = admin.get("/api/finance/payments")
    assert wrong_role.status_code == 403
    decision_for(records, wrong_role, "RBAC", "deny")

    assert sum(r["event"] == "payment" for r in records) == 1
    assert sum(r["event"] == "coupon_redeemed" for r in records) == 1
    changes = [r["to_state"] for r in records if r["event"] == "order_state_change"]
    assert changes == ["Paid", "Shipped"]
    serialized = json.dumps(records)
    for private in (
        "PRIVATE-ADDRESS",
        "PRIVATE-TRACKING",
        "PRIVATE-PRODUCT-NAME",
        "TEST-APPROVE",
        "UNTRUSTED-CLIENT-CORRELATION",
    ):
        assert private not in serialized

    suspended = request(admin, "POST", f"/api/admin/accounts/{ids['buyer']}/suspend")
    assert suspended.status_code == 200
    blocked = buyer.get("/api/auth/me")
    assert blocked.status_code == 401
    decision_for(records, blocked, "RBAC", "deny")


@pytest.mark.parametrize("policy", ["P1", "P2", "P3", "P4"])
def test_real_handlers_do_not_write_when_each_central_policy_errors(
    app, integrated, monkeypatch, policy
):
    records, gateway, ids = integrated
    client = app.test_client()
    login(client, "buyer" if policy == "P3" else "seller")
    with app.app_context():
        order = Order(
            buyer_id=ids["buyer"],
            seller_id=ids["seller"],
            status="Paid",
            shipping_address="PRIVATE-ADDRESS",
            subtotal_cents=100,
            discount_cents=0,
            total_cents=100,
        )
        db.session.add(order)
        db.session.commit()
        order_id = order.id
        stock_before = db.session.get(Product, ids["Demo Notebook"]).stock

    def broken(*args):
        raise RuntimeError("PRIVATE-POLICY-EXCEPTION")

    monkeypatch.setitem(POLICIES, policy, broken)
    if policy == "P3":
        path, payload = "/api/checkout", body(ids["Demo Notebook"])
    elif policy == "P4":
        path, payload = f"/api/seller/orders/{order_id}/ship", {"tracking_number": "TRACK"}
    else:
        path, payload = f"/api/seller/products/{ids['Demo Notebook']}/publish", None
    response = request(client, "POST", path, payload)
    assert response.status_code == 403 and gateway.calls == 0
    decision_for(records, response, policy, "deny")
    assert any(r.get("policy") == policy and r.get("reason") == "policy_error" for r in records)
    with app.app_context():
        assert db.session.get(Order, order_id).status == "Paid"
        assert db.session.get(Product, ids["Demo Notebook"]).stock == stock_before
    assert not any(
        r["event"] in {"payment", "order_state_change", "product_published"} for r in records
    )
    assert "PRIVATE-POLICY-EXCEPTION" not in response.text + json.dumps(records)
