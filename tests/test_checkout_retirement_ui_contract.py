"""Only durable retirement can authorize the checkout UI to discard a key."""

from sqlalchemy import select

from marketplace.models import CheckoutAttempt, Product, db
from tests import checkout_fakes
from tests.checkout_fakes import FakeGateway
from tests.conftest import login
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
