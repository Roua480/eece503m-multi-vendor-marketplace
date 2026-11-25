"""T12/T40 recovery after the gateway charged but the marketplace rolled back (Abd Rahman).

Review finding (Nour, November 2026): the checkout attempt row that binds a client key to
its request fingerprint used to live in the order transaction, so a rollback after the
charge erased it. A modified checkout with the same key and the same amount could then
receive the original request's stored charge. These tests prove the fix:

- the binding is committed before the gateway call and survives the rollback;
- an unchanged retry resumes it and the gateway returns the SAME charge (one charge);
- any modified retry gets 409 without calling the gateway at all;
- the gateway key itself is bound to the request fingerprint (defence in depth).

The gateway is the test-only FakeGateway; real gateway persistence is Nour's W1/W2 work.
"""

import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace.models import CheckoutAttempt, Order, Payment, Product, db
from marketplace.services.checkout_input import parse_checkout_request, request_fingerprint
from marketplace.services.errors import ConflictError
from tests import checkout_fakes
from tests.checkout_fakes import FakeGateway
from tests.conftest import login
from tests.test_checkout import ADDRESS, body, count, post, stock


def _fail_after_charge(*args):
    raise ConflictError("Simulated failure after the gateway charged.")


@pytest.fixture
def audit(app):
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    return records


@pytest.fixture
def notebook(app):
    with app.app_context():
        return db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))


@pytest.fixture
def charged_then_rolled_back(app, client, notebook):
    """The gateway approved and stored a charge; the marketplace then rolled back."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, decrement_stock=_fail_after_charge
    )
    login(client)
    payload = body(notebook)
    first = post(client, payload)
    assert first.status_code == 409
    assert first.json["error"]["details"]["payment_attempted"] is True
    assert gateway.calls == 1 and len(gateway.charges) == 1
    assert count(app, Order) == 0 and stock(app, notebook) == 10
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)  # Failure is gone now.
    return gateway, payload


def test_binding_survives_the_rollback_unresolved(app, charged_then_rolled_back):
    _, payload = charged_then_rolled_back
    fingerprint = request_fingerprint(parse_checkout_request(payload))
    with app.app_context():
        attempts = list(db.session.scalars(select(CheckoutAttempt)))
    assert [(a.request_hash, a.order_id) for a in attempts] == [(fingerprint, None)]


def test_unchanged_retry_completes_with_the_original_charge(
    app, client, notebook, charged_then_rolled_back, audit
):
    gateway, payload = charged_then_rolled_back
    original_charge = next(iter(gateway.charges.values()))["charge_id"]
    retry = post(client, payload)
    assert retry.status_code == 201 and retry.json["order"]["status"] == "Paid"
    assert len(gateway.charges) == 1  # The gateway returned its stored charge: no second one.
    with app.app_context():
        payment = db.session.scalar(select(Payment))
        attempt = db.session.scalar(select(CheckoutAttempt))
        assert payment.charge_id == original_charge
        assert attempt.order_id == retry.json["order"]["id"]
    assert stock(app, notebook) == 9
    paid = [r for r in audit if r["event"] == "payment"]
    assert [r["charge_id"] for r in paid] == [original_charge]
    assert ADDRESS not in json.dumps(audit)
    again = post(client, payload)  # Later retries are plain replays.
    assert again.status_code == 200 and again.json["replayed"] is True
    assert again.json["order"]["id"] == retry.json["order"]["id"]


@pytest.mark.parametrize("change", ["address", "card", "items_same_total", "quantity"])
def test_modified_retry_cannot_reuse_the_original_charge(
    app, client, notebook, charged_then_rolled_back, change
):
    """Nour's scenario: same key, same (or different) amount, different request."""
    gateway, payload = charged_then_rolled_back
    modified = json.loads(json.dumps(payload))
    if change == "address":
        modified["shipping_address"] = "Another street, Beirut"
    elif change == "card":
        modified["test_card_label"] = "TEST-DECLINE"
    elif change == "quantity":
        modified["items"][0]["quantity"] = 2
    else:
        with app.app_context():
            seller_id = db.session.get(Product, notebook).seller_id
            twin = Product(
                seller_id=seller_id,
                name="Twin Notebook",
                description="Same seller, same price",
                price_cents=2000,
                stock=5,
                status="Published",
            )
            db.session.add(twin)
            db.session.commit()
            modified["items"] = [{"product_id": twin.id, "quantity": 1}]
    calls = gateway.calls
    response = post(client, modified)
    assert response.status_code == 409
    assert response.json["error"]["details"]["payment_attempted"] is True
    assert gateway.calls == calls  # Refused BEFORE the gateway: nothing can be reused.
    assert len(gateway.charges) == 1 and count(app, Order) == 0
    assert stock(app, notebook) == 10


def test_request_binding_is_committed_before_the_gateway_is_called(app, client, notebook):
    seen = []
    gateway = FakeGateway()

    def observing_charge(payload):
        # An independent connection sees only COMMITTED rows.
        with Session(db.engine) as peer:
            seen.extend((a.request_hash, a.order_id) for a in peer.scalars(select(CheckoutAttempt)))
        return gateway.charge_gateway(payload)

    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, charge_gateway=observing_charge
    )
    login(client)
    payload = body(notebook)
    assert post(client, payload).status_code == 201
    assert seen == [(request_fingerprint(parse_checkout_request(payload)), None)]


def test_pre_payment_failure_of_a_resumed_attempt_keeps_its_binding(
    app, client, notebook, charged_then_rolled_back
):
    """A resumed attempt may already be charged, so it is never released."""
    gateway, payload = charged_then_rolled_back
    with app.app_context():
        db.session.get(Product, notebook).stock = 0
        db.session.commit()
    response = post(client, payload)
    assert response.status_code == 409
    assert response.json["error"]["details"]["payment_attempted"] is True
    assert gateway.calls == 1 and count(app, CheckoutAttempt) == 1


def test_pre_payment_failure_keeps_the_binding_for_that_exact_request(app, client, notebook):
    """Review M1: a binding is never deleted. The browser discards its key after an explicit
    payment_attempted=false and uses a new one; a reused key must carry the same request."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    payload = body(notebook, 11)  # More than the 10 in stock.
    rejected = post(client, payload)
    assert rejected.status_code == 409
    assert rejected.json["error"]["details"]["payment_attempted"] is False
    assert count(app, CheckoutAttempt) == 1 and gateway.calls == 0
    corrected = dict(payload, items=[{"product_id": notebook, "quantity": 1}])
    reused = post(client, corrected)  # Same key, different cart.
    assert reused.status_code == 409
    assert reused.json["error"]["details"]["payment_attempted"] is True
    assert post(client, body(notebook)).status_code == 201  # A new key works.
    with app.app_context():
        db.session.get(Product, notebook).stock = 20
        db.session.commit()
    resumed = post(client, payload)  # The same request, once possible, completes.
    assert resumed.status_code == 201 and resumed.json["order"]["items"][0]["quantity"] == 11


def test_resumer_charge_survives_the_creators_pre_payment_failure(app, client, notebook):
    """Review M1 sequence: the creator fails before payment, a resumer is charged and then
    rolls back. The binding must still exist so the charge stays recoverable."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    payload = body(notebook)
    with app.app_context():
        db.session.get(Product, notebook).stock = 0
        db.session.commit()
    creator = post(client, payload)  # Creator: stops before dispatch.
    assert creator.status_code == 409
    assert creator.json["error"]["details"]["payment_attempted"] is False
    with app.app_context():
        db.session.get(Product, notebook).stock = 10
        db.session.commit()
    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, decrement_stock=_fail_after_charge
    )
    resumer = post(client, payload)  # Resumer: charged, then rolled back.
    assert resumer.status_code == 409
    assert resumer.json["error"]["details"]["payment_attempted"] is True
    assert len(gateway.charges) == 1
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    changed = post(client, dict(payload, shipping_address="Another street, Beirut"))
    assert changed.status_code == 409 and gateway.calls == 1  # Binding intact.
    recovered = post(client, payload)
    assert recovered.status_code == 201 and len(gateway.charges) == 1


def test_lost_binding_still_cannot_reuse_the_original_charge(
    app, client, notebook, charged_then_rolled_back
):
    """Step 6 defence in depth over HTTP: even with the binding row deleted, a different
    cart at the same total under the same key gets a NEW charge, never the stored one."""
    gateway, payload = charged_then_rolled_back
    original_charge = next(iter(gateway.charges.values()))["charge_id"]
    with app.app_context():
        db.session.query(CheckoutAttempt).delete()
        seller_id = db.session.get(Product, notebook).seller_id
        twin = Product(
            seller_id=seller_id,
            name="Twin Notebook",
            description="Same seller, same price",
            price_cents=2000,
            stock=5,
            status="Published",
        )
        db.session.add(twin)
        db.session.commit()
        twin_id = twin.id
    other_cart = dict(payload, items=[{"product_id": twin_id, "quantity": 1}])
    response = post(client, other_cart)
    assert response.status_code == 201
    assert len(gateway.charges) == 2
    with app.app_context():
        payment = db.session.scalar(select(Payment))
        assert payment.charge_id != original_charge


def test_post_charge_rollback_is_audited_for_reconciliation(app, client, notebook, audit):
    """Review S1: the log names the exact charge that has no order (T40)."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, decrement_stock=_fail_after_charge
    )
    login(client)
    assert post(client, body(notebook)).status_code == 409
    stored = next(iter(gateway.charges.values()))
    events = [r for r in audit if r["event"] == "payment_unrecorded"]
    assert len(events) == 1
    assert events[0]["charge_id"] == stored["charge_id"]
    assert events[0]["payment_status"] == "Approved"
    assert events[0]["amount_cents"] == 2000
    assert events[0]["reason"] == "post_charge_rollback"
    assert ADDRESS not in json.dumps(audit)
