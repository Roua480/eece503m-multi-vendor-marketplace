"""W4: broader Section 2 scenario with ALL real modules (Abd Rahman).

Real inventory, real coupons, the real gateway client over HTTP to the real gateway
service, and two independent migrated PostgreSQL databases (marketplace and gateway).
Nothing in the payment path is faked (asserted: no injected checkout ports). Gateway
HTTP calls are counted from the gateway's own request log. Complements Nour's focused real-gateway tests
in test_gateway_postgres.py by walking one Buyer/Seller/Finance flow end to end and
checking both databases and the audit log after every step.
"""

import json

import pytest
from sqlalchemy import func, select

from marketplace.models import Coupon, CouponUse, Order, Payment, Product, User, db
from tests.test_checkout_postgres import _client, _payload
from tests.test_checkout_postgres import world as world
from tests.test_gateway_postgres import checkout_with_gateway as checkout_with_gateway
from tests.test_gateway_postgres import pg_gateway as pg_gateway
from tests.test_gateway_postgres import stored_charges, submit

pytestmark = pytest.mark.postgres
PAYMENT_FIELDS = {"id", "order_id", "charge_id", "status", "amount_cents", "currency", "created_at"}


def _stock(app, product_id):
    with app.app_context():
        return db.session.get(Product, product_id).stock


def _coupon_state(app, code):
    with app.app_context():
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == code))
        uses = db.session.scalar(
            select(func.count()).select_from(CouponUse).where(CouponUse.coupon_id == coupon.id)
        )
        return coupon.uses_count, uses


def _gateway_calls(pg_gateway):
    """HTTP requests that actually reached the gateway's /api/charges endpoint."""
    return len(pg_gateway[0].extensions["test_charge_requests"])


def test_section2_scenario_with_the_real_gateway(checkout_with_gateway, pg_gateway):
    world = checkout_with_gateway
    app, audit = world["app"], world["audit_records"]
    # Nothing in the payment path is faked: no injected ports, real client over HTTP.
    assert "checkout_ports" not in app.extensions
    assert app.config["GATEWAY_URL"].startswith("http://127.0.0.1:")
    product_id = world["plenty"][0]
    code = world["per_buyer_coupon"]  # 10 % off, once per Buyer.
    buyer, buyer_token = _client(app, world["buyers"][0])
    other, other_token = _client(app, world["buyers"][1])
    with app.app_context():
        seller_email = db.session.get(User, db.session.get(Product, product_id).seller_id).email
        finance_email = db.session.scalar(
            select(User.email).where(User.is_finance, User.full_name == "Checkout Test")
        )
    seller, seller_token = _client(app, seller_email)
    finance, _ = _client(app, finance_email)

    # 1. Paid order with a coupon: server-side total, real signed charge, both databases.
    payload = _payload(product_id, coupon_code=code)
    paid = submit(buyer, buyer_token, payload)
    assert paid.status_code == 201, paid.json
    order = paid.json["order"]
    assert order["status"] == "Paid" and order["total_cents"] == 900
    order_id = order["id"]
    (charge,) = stored_charges(pg_gateway)
    assert (charge.status, charge.amount_cents, charge.currency) == ("Approved", 900, "USD")
    with app.app_context():
        payment = db.session.scalars(select(Payment).where(Payment.order_id == order_id)).one()
        assert (payment.charge_id, payment.amount_cents) == (charge.id, 900)
    assert _stock(app, product_id) == 49
    assert _coupon_state(app, code) == (1, 1)

    # 2. Same key, same request: replay, no new charge, no second stock or coupon change.
    replay = submit(buyer, buyer_token, payload)
    assert replay.status_code == 200 and replay.json["replayed"] is True
    assert replay.json["order"]["id"] == order_id
    # 3. Same key, changed request: refused before the gateway.
    changed = submit(buyer, buyer_token, dict(payload, shipping_address="Elsewhere, Beirut"))
    assert changed.status_code == 409
    assert changed.json["error"]["details"]["payment_attempted"] is True
    # 4. Client-supplied total and status are rejected before any charge.
    tampered = submit(buyer, buyer_token, dict(_payload(product_id), total_cents=1, status="Paid"))
    assert tampered.status_code == 422
    # 5. The coupon cannot be used twice by the same Buyer, even with a new key.
    reused = submit(buyer, buyer_token, _payload(product_id, coupon_code=code))
    assert reused.status_code == 409
    assert _gateway_calls(pg_gateway) == 1  # Steps 2-5 sent no request to the gateway.
    assert len(stored_charges(pg_gateway)) == 1
    assert _stock(app, product_id) == 49 and _coupon_state(app, code) == (1, 1)

    # 6. Declined card WITH a coupon (T20): Failed order keeps the attempted coupon and
    #    discount, but no stock, no coupon use, and the coupon stays usable for that Buyer.
    declined = submit(
        other,
        other_token,
        _payload(product_id, coupon_code=code, test_card_label="TEST-DECLINE"),
    )
    assert declined.status_code == 201, declined.json
    failed = declined.json["order"]
    assert failed["status"] == "Failed"
    assert failed["coupon_id"] is not None and failed["discount_cents"] == 100
    assert _gateway_calls(pg_gateway) == 2
    statuses = sorted(c.status for c in stored_charges(pg_gateway))
    assert statuses == ["Approved", "Declined"]
    assert _stock(app, product_id) == 49
    assert _coupon_state(app, code) == (1, 1)
    with app.app_context():
        other_id = db.session.scalar(select(User.id).where(User.email == world["buyers"][1]))
        assert (
            db.session.scalar(
                select(func.count()).select_from(CouponUse).where(CouponUse.buyer_id == other_id)
            )
            == 0
        )
    retried = submit(other, other_token, _payload(product_id, coupon_code=code))
    assert retried.status_code == 201 and retried.json["order"]["status"] == "Paid"
    assert _coupon_state(app, code) == (2, 2) and _stock(app, product_id) == 48
    assert _gateway_calls(pg_gateway) == 3

    # 7. Ownership: another Buyer cannot read this order.
    assert other.get(f"/api/buyer/orders/{order_id}").status_code in {403, 404}

    # 8. Seller ships, Buyer confirms delivery.
    shipped = seller.post(
        f"/api/seller/orders/{order_id}/ship",
        json={"tracking_number": "W4-TRACKING"},
        headers={"X-CSRFToken": seller_token},
    )
    assert shipped.status_code == 200 and shipped.json["order"]["status"] == "Shipped"
    delivered = buyer.post(
        f"/api/buyer/orders/{order_id}/deliver", json={}, headers={"X-CSRFToken": buyer_token}
    )
    assert delivered.status_code == 200 and delivered.json["order"]["status"] == "Delivered"

    # 9. Finance sees both payments with the gateway's charge IDs, no contact data.
    listed = finance.get("/api/finance/payments")
    assert listed.status_code == 200
    assert all(set(item) == PAYMENT_FIELDS for item in listed.json["items"])  # OpenAPI only.
    by_order = {p["order_id"]: p for p in listed.json["items"]}
    assert by_order[order_id]["charge_id"] == charge.id
    assert by_order[order_id]["status"] == "Approved"
    assert by_order[failed["id"]]["status"] == "Declined"
    for private in ("Race Street", *world["buyers"]):
        assert private not in listed.text

    # 10. Audit: one payment event per outcome, the real charge IDs, no address.
    payments = [r for r in audit if r.get("event") == "payment"]
    assert sorted(r["payment_status"] for r in payments) == ["Approved", "Approved", "Declined"]
    assert charge.id in {r["charge_id"] for r in payments}
    logged = json.dumps(audit)
    for private in ("Race Street", "TEST-APPROVE", "TEST-DECLINE", *world["buyers"]):
        assert private not in logged
    with app.app_context():
        assert db.session.get(Order, order_id).status == "Delivered"
