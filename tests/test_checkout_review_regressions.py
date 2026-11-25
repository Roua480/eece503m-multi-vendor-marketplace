"""Locked session checks and safe first-request conflict recovery (T07/T12)."""

import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace import auth
from marketplace.models import CheckoutAttempt, Coupon, Order, Product, User, db
from marketplace.services import checkout as service
from marketplace.services.errors import ConflictError
from tests.checkout_fakes import FakeGateway, ports
from tests.conftest import csrf, login
from tests.test_checkout import body, count, post


@pytest.fixture
def world(app, client):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = ports(gateway)
    buyer_id = login(client)["id"]
    with app.app_context():
        product_id = db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))
    return gateway, buyer_id, product_id


@pytest.fixture
def audit(app):
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    return records


@pytest.mark.parametrize("change", ["logout", "password", "phone"])
def test_committed_session_revocation_after_guard_blocks_payment(
    app, client, world, monkeypatch, change, audit
):
    gateway, buyer_id, product_id = world
    original = service._reserve

    def revoke(session, buyer_id, key, fingerprint):
        # An independent connection commits the same version change made by
        # logout/password/phone routes after the HTTP guard, before Buyer locking.
        with Session(session.get_bind()) as peer:
            user = peer.get(User, buyer_id)
            user.session_version += 1
            if change == "password":
                user.password_hash = "changed-password-hash"
            elif change == "phone":
                user.phone = "+96170123457"
                user.verified_phone_key = None
            peer.commit()
        return original(session, buyer_id, key, fingerprint)

    monkeypatch.setattr(service, "_reserve", revoke)
    response = post(client, body(product_id))
    assert response.status_code == 403
    assert response.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0
    assert any(
        record.get("decision") == "deny"
        and record.get("policy") == "account"
        and record.get("reason") == "session_invalid"
        for record in audit
    )
    # The binding is kept even before payment (review M1): it is never deleted.
    assert count(app, Order) == 0 and count(app, CheckoutAttempt) == 1
    with app.app_context():
        assert db.session.get(User, buyer_id).session_version == 2
        assert db.session.get(Product, product_id).stock == 10


@pytest.mark.parametrize("wait", ["before_buyer_lock", "after_product_load"])
def test_absolute_session_expiry_during_checkout_is_denied_before_gateway(
    app, client, world, monkeypatch, wait, audit
):
    gateway, _, product_id = world
    with client.session_transaction() as session:
        expires = session["authenticated_at"] + app.config["AUTH_SESSION_MAX_AGE_SECONDS"]

    def expire():
        monkeypatch.setattr(auth, "session_now", lambda: expires)

    if wait == "before_buyer_lock":
        original = service._reserve

        def reserve(*args):
            result = original(*args)
            expire()
            return result

        monkeypatch.setattr(service, "_reserve", reserve)
    else:
        original = app.extensions["checkout_ports"].load_checkout_products

        def load(*args, **kwargs):
            result = original(*args, **kwargs)
            expire()
            return result

        app.extensions["checkout_ports"] = ports(gateway, load_checkout_products=load)
    response = post(client, body(product_id))
    assert response.status_code == 403
    assert response.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0
    assert any(
        record.get("decision") == "deny"
        and record.get("policy") == "account"
        and record.get("reason") == "session_invalid"
        for record in audit
    )
    # The binding is kept even before payment (review M1): it is never deleted.
    assert count(app, Order) == 0 and count(app, CheckoutAttempt) == 1


@pytest.mark.parametrize("conflict", ["stock", "coupon_cap", "buyer_reuse"])
def test_definitive_new_attempt_conflicts_report_no_payment(app, client, world, conflict):
    gateway, _, product_id = world
    payload = body(product_id, coupon_code="WELCOME10")
    expected_calls = 0
    if conflict == "buyer_reuse":
        assert post(client, payload).status_code == 201
        expected_calls = 1
        payload = body(product_id, coupon_code="WELCOME10")
    else:
        with app.app_context():
            if conflict == "stock":
                db.session.get(Product, product_id).stock = 0
            else:
                coupon = db.session.scalar(select(Coupon).where(Coupon.code == "WELCOME10"))
                coupon.uses_count = coupon.max_uses
            db.session.commit()
    response = post(client, payload)
    assert response.status_code == 409
    assert response.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == expected_calls
    assert count(app, Order) == expected_calls
    assert count(app, CheckoutAttempt) == expected_calls + 1  # Binding kept (M1).


def test_post_charge_conflict_preserves_uncertainty_and_rolls_back(app, client, world):
    gateway, _, product_id = world

    def fail(*args):
        raise ConflictError("Simulated post-charge conflict.")

    app.extensions["checkout_ports"] = ports(gateway, decrement_stock=fail)
    response = post(client, body(product_id))
    assert response.status_code == 409
    assert response.json["error"]["details"]["payment_attempted"] is True
    assert gateway.calls == 1
    assert count(app, Order) == 0
    # T12/T40 (Nour's review finding): the request binding survives the rollback, so
    # the key cannot later be reused for a modified checkout.
    assert count(app, CheckoutAttempt) == 1
    with app.app_context():
        assert db.session.get(Product, product_id).stock == 10


@pytest.mark.parametrize("previous", ["paid", "pending"])
def test_reused_or_unresolved_keys_never_report_safe_to_discard(app, client, world, previous):
    gateway, buyer_id, product_id = world
    payload = body(product_id)
    if previous == "paid":
        assert post(client, payload).status_code == 201
        payload["items"][0]["quantity"] = 2
    else:
        # An unresolved attempt bound to the ORIGINAL request; this retry changes it.
        original = dict(payload, items=[{"product_id": product_id, "quantity": 2}])
        parsed = service.parse_checkout_request(original)
        with app.app_context():
            db.session.add(
                CheckoutAttempt(
                    buyer_id=buyer_id,
                    idempotency_key=parsed.idempotency_key,
                    request_hash=service.request_fingerprint(parsed),
                )
            )
            db.session.commit()
    response = post(client, payload)
    assert response.status_code == 409
    assert response.json["error"]["details"]["payment_attempted"] is True
    assert gateway.calls == (1 if previous == "paid" else 0)


def test_unchanged_retry_of_an_unresolved_attempt_resumes_it(app, client, world):
    """T40: same key + same request with no order resumes (gateway returns its stored charge)."""
    gateway, buyer_id, product_id = world
    payload = body(product_id)
    parsed = service.parse_checkout_request(payload)
    with app.app_context():
        db.session.add(
            CheckoutAttempt(
                buyer_id=buyer_id,
                idempotency_key=parsed.idempotency_key,
                request_hash=service.request_fingerprint(parsed),
            )
        )
        db.session.commit()
    response = post(client, payload)
    assert response.status_code == 201 and response.json["order"]["status"] == "Paid"
    assert gateway.calls == 1 and count(app, Order) == count(app, CheckoutAttempt) == 1


@pytest.mark.parametrize("change", ["draft", "deleted"])
def test_guard_rejections_allow_a_new_corrected_checkout(app, client, world, audit, change):
    gateway, _, product_id = world
    assert client.get("/checkout").status_code == 200
    with app.app_context():
        product = db.session.get(Product, product_id)
        if change == "draft":
            product.status = "Draft"
        else:
            db.session.delete(product)
        replacement = db.session.scalar(select(Product.id).where(Product.name == "Last Unit"))
        db.session.commit()
    response = post(client, body(product_id))
    assert response.status_code == (403 if change == "draft" else 422)
    assert response.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0
    assert count(app, Order) == count(app, CheckoutAttempt) == 0
    assert any(
        row.get("action") == "checkout.create" and row.get("decision") == "deny" for row in audit
    )
    assert post(client, body(replacement)).status_code == 201
    assert gateway.calls == 1


def test_checkout_role_denial_reports_no_payment_without_weakening_rbac(app, world):
    gateway, _, product_id = world
    staff = app.test_client()
    login(staff, "finance")
    response = post(staff, body(product_id))
    assert response.status_code == 403
    assert response.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0


def test_noncheckout_guard_errors_keep_their_existing_envelope(client, world):
    response = client.post("/api/admin/accounts/unknown/suspend", json={}, headers=csrf(client))
    assert response.status_code == 403
    assert "details" not in response.json["error"]
