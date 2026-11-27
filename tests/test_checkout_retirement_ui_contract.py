"""Only durable retirement can authorize the checkout UI to discard a key."""

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from marketplace.models import CheckoutAttempt, Product, db
from tests import checkout_fakes
from tests.checkout_fakes import FakeGateway
from tests.conftest import csrf, login
from tests.test_checkout import body, post


def test_expired_coupon_returns_retirement_proof_and_corrected_cart_succeeds(app, client):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    with app.app_context():
        product_id = db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))
    payload = body(product_id, coupon_code="EXPIRED10")
    rejected = post(client, payload)
    assert rejected.status_code == 422
    assert rejected.json["error"]["details"]["checkout_retired"] is True
    with app.app_context():
        assert db.session.scalar(select(CheckoutAttempt)).retired_at is not None
    late = post(client, payload)
    assert late.status_code == 409 and late.json["error"]["code"] == "checkout_retired"
    assert late.json["error"]["details"]["checkout_retired"] is True
    assert gateway.calls == 0
    corrected = body(product_id)
    assert post(client, corrected).status_code == 201
    assert gateway.calls == 1


def test_guard_rejection_does_not_claim_whole_key_retirement(app, client):
    login(client)
    with app.app_context():
        product_id = db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))
    response = post(client, dict(body(product_id), items=[]))
    assert response.status_code == 422
    assert response.json["error"]["details"]["payment_attempted"] is False
    assert "checkout_retired" not in response.json["error"]["details"]


def test_failed_retirement_cannot_release_the_ui_key(app, client, monkeypatch):
    from marketplace.services import checkout as service

    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    monkeypatch.setattr(service, "_retire", lambda *args: False)
    login(client)
    with app.app_context():
        product_id = db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))
    response = post(client, body(product_id, coupon_code="EXPIRED10"))
    assert response.status_code == 422
    assert response.json["error"]["details"]["payment_attempted"] is True
    assert "checkout_retired" not in response.json["error"]["details"]
    assert gateway.calls == 0


@pytest.fixture
def unused_checkout(app, client):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    with app.app_context():
        product_id = db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))
    return gateway, body(product_id)


def retire(client, key):
    return client.post("/api/checkout/retire", json={"idempotency_key": key}, headers=csrf(client))


def test_guard_rejected_checkout_can_be_retired_without_product_authorization(
    app, client, unused_checkout
):
    gateway, payload = unused_checkout
    with app.app_context():
        db.session.get(Product, payload["items"][0]["product_id"]).status = "Draft"
        db.session.commit()
    assert post(client, payload).status_code == 403
    response = retire(client, payload["idempotency_key"])
    assert response.status_code == 200 and response.json == {"checkout_retired": True}
    assert retire(client, payload["idempotency_key"]).status_code == 200
    with app.app_context():
        attempt = db.session.scalar(select(CheckoutAttempt))
        assert attempt.retired_at is not None
        assert attempt.order_id is None
        db.session.get(Product, payload["items"][0]["product_id"]).status = "Published"
        db.session.commit()
    assert post(client, payload).json["error"]["code"] == "checkout_retired"
    assert gateway.calls == 0
    corrected = dict(payload, idempotency_key="corrected-after-guard-key")
    assert post(client, corrected).status_code == 201
    assert gateway.calls == 1


@pytest.mark.parametrize("lease_active", [False, True])
def test_existing_unknown_attempt_cannot_be_retired(app, client, unused_checkout, lease_active):
    from datetime import timedelta

    from marketplace.models import User
    from shared.identifiers import utcnow

    gateway, payload = unused_checkout
    with app.app_context():
        buyer_id = db.session.scalar(select(User.id).where(User.email == "buyer@demo.local"))
        db.session.add(
            CheckoutAttempt(
                buyer_id=buyer_id,
                idempotency_key=payload["idempotency_key"],
                request_hash="0" * 64,
                lease_expires_at=utcnow() + timedelta(seconds=60) if lease_active else None,
            )
        )
        db.session.commit()
    assert retire(client, payload["idempotency_key"]).status_code == 409
    assert gateway.calls == 0
    with app.app_context():
        assert db.session.scalar(select(CheckoutAttempt)).retired_at is None


def test_charged_then_rolled_back_attempt_cannot_be_retired(app, client, unused_checkout):
    from marketplace.services.errors import ConflictError

    gateway, payload = unused_checkout

    def fail(*args):
        raise ConflictError("Simulated rollback after charge")

    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway, decrement_stock=fail)
    assert post(client, payload).status_code == 409
    assert gateway.calls == 1
    assert retire(client, payload["idempotency_key"]).status_code == 409
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    assert post(client, payload).status_code == 201
    assert len(gateway.charges) == 1


def test_completed_attempt_cannot_be_retired(client, unused_checkout):
    _, payload = unused_checkout
    assert post(client, payload).status_code == 201
    assert retire(client, payload["idempotency_key"]).status_code == 409


def test_retirement_is_buyer_scoped(app, client, unused_checkout):
    gateway, payload = unused_checkout
    other = app.test_client()
    login(other, "seller")
    assert retire(other, payload["idempotency_key"]).status_code == 200
    assert post(client, payload).status_code == 201
    assert gateway.calls == 1


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"idempotency_key": True},
        {"idempotency_key": "short"},
        {"idempotency_key": "valid-checkout-key", "buyer_id": "other"},
    ],
)
def test_retirement_rejects_invalid_input(client, unused_checkout, payload):
    assert (
        client.post("/api/checkout/retire", json=payload, headers=csrf(client)).status_code == 422
    )


def test_retirement_requires_buyer_and_csrf(app, client):
    assert retire(client, "valid-checkout-key").status_code == 401
    login(client, "finance")
    assert retire(client, "valid-checkout-key").status_code == 403
    buyer = app.test_client()
    login(buyer)
    assert (
        buyer.post(
            "/api/checkout/retire", json={"idempotency_key": "valid-checkout-key"}
        ).status_code
        == 400
    )


def test_failed_tombstone_commit_preserves_absent_binding(app, client, unused_checkout):
    gateway, payload = unused_checkout

    def fail(session):
        raise RuntimeError("Retirement commit failed")

    event.listen(Session, "before_commit", fail)
    try:
        with pytest.raises(RuntimeError, match="Retirement commit failed"):
            retire(client, payload["idempotency_key"])
    finally:
        event.remove(Session, "before_commit", fail)
    with app.app_context():
        assert db.session.scalar(select(CheckoutAttempt.id)) is None
    assert gateway.calls == 0


@pytest.mark.parametrize("app", [True], indirect=True)
def test_retirement_account_rate_limit_survives_ip_rotation(app, client, unused_checkout):
    for index in range(11):
        response = client.post(
            "/api/checkout/retire",
            json={"idempotency_key": f"unused-checkout-{index:04d}"},
            headers=csrf(client),
            environ_overrides={"REMOTE_ADDR": f"192.0.2.{index + 1}"},
        )
        assert response.status_code == (200 if index < 10 else 429)
