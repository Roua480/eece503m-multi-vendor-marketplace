"""T42 checkout protection: a suspended Seller's products are never sold (Abd Rahman).

Roua hides these products from Buyer catalog/search/product pages. Checkout is the
authoritative backstop: it reads the Seller's CURRENT suspension state on a locked row
inside its own transaction, before any coupon redemption, stock change or charge.
"""

import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace.models import CheckoutAttempt, Coupon, CouponUse, Order, Product, User, db
from marketplace.services import checkout as service
from tests import checkout_fakes
from tests.checkout_fakes import FakeGateway
from tests.conftest import csrf, login
from tests.test_checkout import body, count, post, stock


@pytest.fixture
def audit(app):
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    return records


@pytest.fixture
def shop(app, client):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    with app.app_context():
        product = db.session.scalar(select(Product).where(Product.name == "Demo Notebook"))
        return gateway, product.id, product.seller_id


@pytest.fixture
def suspend_after_guard(monkeypatch):
    """Commit a Seller suspension AFTER the central guard allowed the request, just
    before checkout locks the Buyer/Seller rows. This exercises checkout's own check
    whatever the guard or catalog do (Roua hides these products at that level)."""
    original = service._lock_buyer_and_sellers
    armed = []

    def suspend_then_lock(session, buyer_id, items):
        while armed:
            with Session(db.engine) as admin:  # An independent Admin transaction commits.
                admin.get(User, armed.pop()).suspended = True
                admin.commit()
        return original(session, buyer_id, items)

    monkeypatch.setattr(service, "_lock_buyer_and_sellers", suspend_then_lock)
    return armed.append


def _set_suspended(app, user_id, value):
    with app.app_context():
        db.session.get(User, user_id).suspended = value
        db.session.commit()


def _coupon_uses(app):
    with app.app_context():
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == "WELCOME10"))
        return coupon.uses_count, count(app, CouponUse)


def _assert_nothing_happened(app, gateway, product_id, uses_before):
    assert gateway.calls == 0  # Never charged.
    assert count(app, Order) == 0  # No Paid (or Failed) order.
    assert stock(app, product_id) == 10  # No stock consumed.
    assert _coupon_uses(app) == uses_before  # No coupon redeemed.


def test_already_suspended_seller_is_rejected_before_any_side_effect(app, client, shop):
    """Layer-independent: whether the guard or checkout rejects, nothing happens."""
    gateway, product_id, seller_id = shop
    _set_suspended(app, seller_id, True)
    uses_before = _coupon_uses(app)
    response = post(client, body(product_id, coupon_code="WELCOME10"))
    assert response.status_code == 403
    assert response.json["error"]["details"]["payment_attempted"] is False
    _assert_nothing_happened(app, gateway, product_id, uses_before)


def test_cart_built_before_suspension_is_rejected_at_checkout(app, client, shop):
    """The Buyer loaded the page and previewed the coupon while the Seller was active."""
    gateway, product_id, seller_id = shop
    assert client.get("/checkout").status_code == 200
    preview = client.post(
        "/api/coupons/preview",
        json={"items": [{"product_id": product_id, "quantity": 1}], "coupon_code": "WELCOME10"},
        headers=csrf(client),
    )
    assert preview.status_code == 200
    uses_before = _coupon_uses(app)
    _set_suspended(app, seller_id, True)  # Suspended after the cart was built.
    response = post(client, body(product_id, coupon_code="WELCOME10"))
    assert response.status_code == 403
    assert response.json["error"]["details"]["payment_attempted"] is False
    _assert_nothing_happened(app, gateway, product_id, uses_before)


def test_suspension_committed_after_the_route_gate_is_seen_on_the_locked_row(
    app, client, shop, suspend_after_guard, audit
):
    """Concurrent suspension committed after the guard (and the binding commit), before
    checkout locks the Seller row: checkout's fresh locked read rejects it."""
    gateway, product_id, seller_id = shop
    uses_before = _coupon_uses(app)
    suspend_after_guard(seller_id)
    response = post(client, body(product_id, coupon_code="WELCOME10"))
    assert response.status_code == 403
    assert response.json["error"]["code"] == "forbidden"
    details = response.json["error"]["details"]
    assert details["payment_attempted"] is False
    assert details["checkout_retired"] is True  # The UI may start a corrected checkout.
    _assert_nothing_happened(app, gateway, product_id, uses_before)
    with app.app_context():
        assert db.session.scalar(select(CheckoutAttempt)).retired_at is not None
    # A business-state check (like stock), not a policy: no invented "T42" policy is
    # logged; the central guard's own P3 decision for this request was "allow".
    assert not [r for r in audit if r.get("policy") == "T42"]
    p3 = [r for r in audit if r.get("action") == "checkout.create" and r.get("policy") == "P3"]
    assert p3 and all(r["decision"] == "allow" for r in p3)


def test_reactivation_restores_eligibility_with_a_new_checkout(
    app, client, shop, suspend_after_guard
):
    gateway, product_id, seller_id = shop
    payload = body(product_id)
    suspend_after_guard(seller_id)
    assert post(client, payload).status_code == 403
    _set_suspended(app, seller_id, False)  # Admin reactivation.
    retired = post(client, payload)  # The rejected key stays closed (no charge possible).
    assert retired.status_code == 409 and retired.json["error"]["code"] == "checkout_retired"
    fresh = post(client, body(product_id))  # A new checkout is eligible again.
    assert fresh.status_code == 201 and gateway.calls == 1
    assert stock(app, product_id) == 9


def test_order_paid_before_suspension_is_never_charged_again(app, client, shop):
    """Idempotency is unchanged: the existing order is replayed (or the guard refuses),
    never charged again; new purchases are refused."""
    gateway, product_id, seller_id = shop
    payload = body(product_id)
    first = post(client, payload)
    assert first.status_code == 201
    _set_suspended(app, seller_id, True)
    replay = post(client, payload)
    assert replay.status_code in {200, 403}
    if replay.status_code == 200:
        assert replay.json["replayed"] is True
        assert replay.json["order"]["id"] == first.json["order"]["id"]
    assert post(client, body(product_id)).status_code == 403
    assert gateway.calls == 1 and stock(app, product_id) == 9


def test_resumed_attempt_of_a_now_suspended_seller_keeps_recovery(
    app, client, shop, suspend_after_guard
):
    """A charge stored before suspension (marketplace rolled back) cannot complete into an
    order for a suspended Seller. The key keeps payment_attempted=true and no retirement
    proof, so the stored charge stays recoverable/reconcilable (T40), never doubled."""
    gateway, product_id, seller_id = shop

    def fail_after_charge(*args):
        raise service.ConflictError("Simulated failure after the gateway charged.")

    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, decrement_stock=fail_after_charge
    )
    payload = body(product_id)
    assert post(client, payload).status_code == 409
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    suspend_after_guard(seller_id)
    response = post(client, payload)
    assert response.status_code == 403
    assert response.json["error"]["details"]["payment_attempted"] is True
    assert "checkout_retired" not in response.json["error"]["details"]
    assert len(gateway.charges) == 1 and count(app, Order) == 0
    _set_suspended(app, seller_id, False)
    recovered = post(client, payload)  # After reactivation the same key recovers it.
    assert recovered.status_code == 201 and len(gateway.charges) == 1
