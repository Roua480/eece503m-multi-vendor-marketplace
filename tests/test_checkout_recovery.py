"""T12/T40 recovery after the gateway charged but the marketplace rolled back (Abd Rahman).

Review finding (Nour, November 2026): the checkout attempt row that binds a client key to
its request fingerprint used to live in the order transaction, so a rollback after the
charge erased it. A modified checkout with the same key and the same amount could then
receive the original request's stored charge. These tests prove the fix:

- the binding is committed before the gateway call and survives the rollback;
- an unchanged retry resumes it and the gateway returns the SAME charge (one charge);
- any modified retry gets 409 without calling the gateway at all;
- the gateway key itself is bound to the request fingerprint (defence in depth);
- (Nour, November 27) payment_attempted=false is sent only for a RETIRED attempt: the
  creator holds a lease, so no duplicate can charge before it retires the key.

The gateway is the test-only FakeGateway; real gateway persistence is Nour's W1/W2 work.
"""

import json
import threading
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace.models import CheckoutAttempt, Order, Payment, Product, User, db
from marketplace.services import checkout as service
from marketplace.services.checkout_input import parse_checkout_request, request_fingerprint
from marketplace.services.errors import ConflictError
from shared.identifiers import utcnow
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


def _attempt(app):
    with app.app_context():
        return db.session.scalar(select(CheckoutAttempt))


def test_pre_payment_failure_retires_the_key_for_good(app, client, notebook):
    """Review M1 + Nour (Nov 27): the binding is never deleted. payment_attempted=false is
    sent only after the attempt is RETIRED, so the browser may discard the key and no
    request, unchanged or not, can ever charge under it afterwards."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    payload = body(notebook, 11)  # More than the 10 in stock.
    rejected = post(client, payload)
    assert rejected.status_code == 409
    assert rejected.json["error"]["code"] == "conflict"
    assert rejected.json["error"]["details"]["payment_attempted"] is False
    attempt = _attempt(app)
    assert count(app, CheckoutAttempt) == 1 and gateway.calls == 0
    assert attempt.retired_at is not None
    assert attempt.lease_token is None and attempt.lease_expires_at is None
    corrected = dict(payload, items=[{"product_id": notebook, "quantity": 1}])
    reused = post(client, corrected)  # Same key, different cart.
    assert reused.status_code == 409
    assert reused.json["error"]["code"] == "checkout_retired"
    assert reused.json["error"]["details"]["payment_attempted"] is False
    assert post(client, body(notebook)).status_code == 201  # A new key works.
    with app.app_context():
        db.session.get(Product, notebook).stock = 20
        db.session.commit()
    again = post(client, payload)  # Even the same request, now possible, stays closed.
    assert again.status_code == 409 and again.json["error"]["code"] == "checkout_retired"
    assert gateway.calls == 1 and count(app, Order) == 1


def test_retired_key_can_never_be_charged(app, client, notebook):
    """Former review M1 sequence: after the creator's pre-payment failure there is no
    resumer any more, so there is no charge to lose and nothing for a new key to repeat."""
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
    late = post(client, payload)  # A delayed duplicate of the same request.
    assert late.status_code == 409 and late.json["error"]["code"] == "checkout_retired"
    assert late.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0 and count(app, Order) == 0
    assert stock(app, notebook) == 10


def test_duplicate_cannot_charge_while_the_creator_holds_the_attempt(
    app, client, notebook, monkeypatch
):
    """Nour's November 27 scenario. A same-key duplicate arrives while the creator still
    owns the attempt. It must not charge; otherwise the creator's pre-payment failure
    would answer payment_attempted=false although a charge exists under the key."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    monkeypatch.setattr(service, "LEASE_WAIT_SECONDS", 0.2)
    login(client)
    peer = app.test_client()  # A second tab of the same buyer.
    login(peer)
    payload = body(notebook)
    original = service._reserve
    seen = []

    def reserve_then_duplicate(session, buyer_id, key, fingerprint):
        token = original(session, buyer_id, key, fingerprint)
        # Between the creator's binding and its lock. A thread gets its own app context,
        # so the duplicate uses its own database session, as a second worker would.
        thread = threading.Thread(target=lambda: seen.append(post(peer, payload)))
        thread.start()
        thread.join(timeout=10)
        with Session(db.engine) as other:  # Then the creator fails before dispatch.
            other.get(Product, notebook).stock = 0
            other.commit()
        return token

    monkeypatch.setattr(service, "_reserve", reserve_then_duplicate)
    creator = post(client, payload)
    monkeypatch.setattr(service, "_reserve", original)
    [duplicate] = seen
    assert duplicate.status_code == 409 and duplicate.json["error"]["code"] == "conflict"
    assert duplicate.json["error"]["details"]["payment_attempted"] is True  # Keep the key.
    assert creator.status_code == 409
    assert creator.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0  # Nobody was charged, so "false" is true for the whole key.
    with app.app_context():
        db.session.get(Product, notebook).stock = 10
        db.session.commit()
    retry = post(peer, payload)  # The duplicate's tab retries the key it kept.
    assert retry.status_code == 409 and retry.json["error"]["code"] == "checkout_retired"
    assert retry.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0 and count(app, Order) == 0


def test_creator_that_stopped_without_cleanup_blocks_resume_only_until_its_lease_ends(
    app, client, notebook, monkeypatch
):
    """A creator that died (no retire, no lease release) may have been about to charge.
    Duplicates wait, then get a retryable 409; after the lease they resume (T40)."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    monkeypatch.setattr(service, "LEASE_WAIT_SECONDS", 0.2)
    login(client)
    payload = body(notebook)
    parsed = parse_checkout_request(payload)
    with app.app_context():
        buyer_id = db.session.scalar(select(User.id).where(User.email == "buyer@demo.local"))
        db.session.add(
            CheckoutAttempt(
                buyer_id=buyer_id,
                idempotency_key=parsed.idempotency_key,
                request_hash=request_fingerprint(parsed),
                lease_token="crashed-creator-token",
                lease_expires_at=utcnow() + timedelta(seconds=30),
            )
        )
        db.session.commit()
    waiting = post(client, payload)
    assert waiting.status_code == 409 and waiting.json["error"]["code"] == "conflict"
    assert waiting.json["error"]["details"]["payment_attempted"] is True
    assert gateway.calls == 0
    with app.app_context():
        db.session.scalar(select(CheckoutAttempt)).lease_expires_at = utcnow() - timedelta(
            seconds=1
        )
        db.session.commit()
    resumed = post(client, payload)  # Takes over (token cleared first), then resumes.
    assert resumed.status_code == 201 and gateway.calls == 1
    attempt = _attempt(app)
    assert attempt.lease_token is None and attempt.lease_expires_at is None


def _run_in_thread(function):
    """A thread has its own app context, hence its own database session (second worker)."""
    seen = []
    thread = threading.Thread(target=lambda: seen.append(function()))
    thread.start()
    thread.join(timeout=10)
    return seen[0]


def test_creator_after_a_takeover_never_claims_no_payment(app, client, notebook, monkeypatch):
    """Review (clock, Low): safety does not depend on time. Here the creator's lease has
    expired and a duplicate takes the attempt over before the creator locks it. The
    creator then no longer owns it and must answer true, whatever its clock says."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    monkeypatch.setattr(service, "ATTEMPT_LEASE", timedelta(seconds=-1))
    login(client)
    peer = app.test_client()
    login(peer)
    payload = body(notebook, 11)  # More than the 10 in stock: both stop before payment.
    original = service._reserve
    seen = []

    def reserve_then_takeover(session, buyer_id, key, fingerprint):
        token = original(session, buyer_id, key, fingerprint)
        seen.append(_run_in_thread(lambda: post(peer, payload)))
        return token

    monkeypatch.setattr(service, "_reserve", reserve_then_takeover)
    creator = post(client, payload)
    [duplicate] = seen
    assert duplicate.json["error"]["details"]["payment_attempted"] is True
    assert creator.status_code == 409
    assert creator.json["error"]["details"]["payment_attempted"] is True
    attempt = _attempt(app)
    assert attempt.retired_at is None and attempt.lease_token is None
    assert gateway.calls == 0


def test_takeover_between_rollback_and_retirement_keeps_the_charge_recoverable(
    app, client, notebook, monkeypatch
):
    """Review (clock, Low), exact sequence: the creator fails before dispatch and rolls
    back; a duplicate takes over, is CHARGED and fails after the charge; only then does
    the creator try to retire. The token is gone, so it refuses and answers true, and the
    charge stays recoverable under the same key."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    peer = app.test_client()
    login(peer)
    payload = body(notebook)
    with app.app_context():
        db.session.get(Product, notebook).stock = 0
        db.session.commit()
    original = service._retire
    seen = []

    def takeover_then_retire(session, attempt_id, lease_token):
        with Session(db.engine) as other:  # The lease runs out; the cart becomes payable.
            other.get(CheckoutAttempt, attempt_id).lease_expires_at = utcnow() - timedelta(
                seconds=1
            )
            other.get(Product, notebook).stock = 10
            other.commit()
        app.extensions["checkout_ports"] = checkout_fakes.ports(
            gateway, decrement_stock=_fail_after_charge
        )
        seen.append(_run_in_thread(lambda: post(peer, payload)))
        app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
        return original(session, attempt_id, lease_token)

    monkeypatch.setattr(service, "_retire", takeover_then_retire)
    creator = post(client, payload)
    [duplicate] = seen
    assert duplicate.status_code == 409
    assert duplicate.json["error"]["details"]["payment_attempted"] is True
    assert len(gateway.charges) == 1  # The duplicate was charged...
    assert creator.status_code == 409
    assert creator.json["error"]["details"]["payment_attempted"] is True  # ...so not false.
    assert _attempt(app).retired_at is None
    recovered = post(client, payload)  # The kept key recovers the one stored charge.
    assert recovered.status_code == 201 and len(gateway.charges) == 1


def test_failed_retirement_answers_true_and_ends_the_lease(app, client, notebook, monkeypatch):
    """Review (Low): if retirement fails the answer is true AND the lease is released, so
    an unchanged retry resumes at once instead of waiting for the lease to expire."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    monkeypatch.setattr(service, "_retire", lambda *args: False)
    login(client)
    payload = body(notebook)
    with app.app_context():
        db.session.get(Product, notebook).stock = 0
        db.session.commit()
    response = post(client, payload)
    assert response.status_code == 409
    assert response.json["error"]["details"]["payment_attempted"] is True
    attempt = _attempt(app)
    assert attempt.retired_at is None and attempt.lease_token is None
    with app.app_context():
        db.session.get(Product, notebook).stock = 10
        db.session.commit()
    assert post(client, payload).status_code == 201 and gateway.calls == 1


def test_creator_failing_before_it_owns_the_attempt_releases_its_token(
    app, client, notebook, monkeypatch
):
    """Second review, Low 1: if the creator fails before owning its attempt (here its
    bounded lock wait gives up), its token is released, so a retry resumes at once
    instead of waiting for the 60 s lease."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    monkeypatch.setattr(service, "LEASE_WAIT_SECONDS", 0.2)
    original = service._lock_resolved_attempt
    calls = []

    def give_up_once(*args):
        calls.append(1)
        if len(calls) == 1:
            raise ConflictError(service.IN_PROGRESS)
        return original(*args)

    monkeypatch.setattr(service, "_lock_resolved_attempt", give_up_once)
    login(client)
    payload = body(notebook)
    first = post(client, payload)
    assert first.status_code == 409
    assert first.json["error"]["details"]["payment_attempted"] is True
    attempt = _attempt(app)
    assert attempt.lease_token is None and attempt.lease_expires_at is None
    retry = post(client, payload)  # Without the release this would wait and get 409.
    assert retry.status_code == 201 and gateway.calls == 1


def test_live_lease_without_token_is_treated_as_held(app, client, notebook, monkeypatch):
    """Second review, Low 2: a row written by a 0004-era creator has a live lease but no
    token. It is held until the lease expires, never resumed under that creator."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    monkeypatch.setattr(service, "LEASE_WAIT_SECONDS", 0.2)
    login(client)
    payload = body(notebook)
    parsed = parse_checkout_request(payload)
    with app.app_context():
        buyer_id = db.session.scalar(select(User.id).where(User.email == "buyer@demo.local"))
        db.session.add(
            CheckoutAttempt(
                buyer_id=buyer_id,
                idempotency_key=parsed.idempotency_key,
                request_hash=request_fingerprint(parsed),
                lease_expires_at=utcnow() + timedelta(seconds=30),
            )
        )
        db.session.commit()
    held = post(client, payload)
    assert held.status_code == 409
    assert held.json["error"]["details"]["payment_attempted"] is True
    assert gateway.calls == 0
    with app.app_context():
        db.session.scalar(select(CheckoutAttempt)).lease_expires_at = utcnow() - timedelta(
            seconds=1
        )
        db.session.commit()
    assert post(client, payload).status_code == 201 and gateway.calls == 1


def test_post_dispatch_failure_releases_the_lease_for_an_immediate_retry(
    app, charged_then_rolled_back
):
    attempt = _attempt(app)
    assert attempt.retired_at is None
    assert attempt.lease_token is None and attempt.lease_expires_at is None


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
