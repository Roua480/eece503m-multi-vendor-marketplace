"""Gateway concurrency and checkout integration against independent migrated databases."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from threading import Barrier, Event, Thread
from time import monotonic
from types import SimpleNamespace
from uuid import uuid4

import pytest
import requests
from flask import request
from sqlalchemy import delete, event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from werkzeug.serving import make_server

from gateway import create_app
from gateway.models import Charge
from gateway.models import db as gateway_db
from marketplace.models import CheckoutAttempt, Coupon, Order, OrderItem, Payment, Product, User, db
from marketplace.services import checkout as checkout_service
from marketplace.services import inventory
from marketplace.services.checkout_input import (
    gateway_idempotency_key,
    parse_checkout_request,
    request_fingerprint,
)
from marketplace.services.errors import ConflictError
from marketplace.services.gateway_client import MAX_RESPONSE_BYTES
from shared.identifiers import utcnow
from shared.payments import verify_result
from tests.test_checkout_postgres import _client, _payload, _race, _wait_for_attempt_lock_waiter
from tests.test_checkout_postgres import world as world
from tests.test_gateway import PAYLOAD, SIGNING_KEY, TOKEN, charge

pytestmark = pytest.mark.postgres


@pytest.fixture
def pg_gateway():
    url = os.environ.get("TEST_GATEWAY_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_GATEWAY_DATABASE_URL to a dedicated migrated PostgreSQL database")
    assert url.startswith("postgresql+psycopg://")
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": url,
            "SQLALCHEMY_ENGINE_OPTIONS": {
                "pool_pre_ping": True,
                "connect_args": {"options": "-c statement_timeout=10000"},
            },
            "GATEWAY_API_TOKEN": TOKEN,
            "PAYMENT_SIGNING_KEY": SIGNING_KEY,
        }
    )
    keys = set()
    app.extensions["test_charge_requests"] = []

    @app.after_request
    def record_test_keys(response):
        if request.path == "/api/charges":
            key = request.get_json()["idempotency_key"]
            keys.add(key)
            app.extensions["test_charge_requests"].append(key)
        return response

    try:
        yield app, keys
    finally:
        with app.app_context():
            gateway_db.session.execute(delete(Charge).where(Charge.idempotency_key.in_(keys)))
            gateway_db.session.commit()
            gateway_db.engine.dispose()


def stored_charges(pg_gateway):
    app, keys = pg_gateway
    with app.app_context():
        return list(
            gateway_db.session.scalars(select(Charge).where(Charge.idempotency_key.in_(keys)))
        )


@pytest.mark.parametrize("different_payload", [False, True])
def test_simultaneous_charge_inserts_have_one_committed_winner(pg_gateway, different_payload):
    app, _ = pg_gateway
    payload = {**PAYLOAD, "idempotency_key": uuid4().hex}
    rival = {**payload, "amount_cents": 5} if different_payload else payload
    barrier = Barrier(2, timeout=5)
    database_errors = []

    with app.app_context():
        engine = gateway_db.engine

    def synchronize_inserts(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO charges"):
            barrier.wait()

    def record_database_error(context):
        database_errors.append(type(context.original_exception))

    event.listen(engine, "before_cursor_execute", synchronize_inserts)
    event.listen(engine, "handle_error", record_database_error)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(charge, app, body) for body in (payload, rival)]
            responses = [future.result(timeout=15) for future in futures]
    finally:
        event.remove(engine, "before_cursor_execute", synchronize_inserts)
        event.remove(engine, "handle_error", record_database_error)
    assert database_errors == []
    assert sorted(response.status_code for response in responses) == (
        [200, 409] if different_payload else [200, 200]
    )
    (stored,) = stored_charges(pg_gateway)
    for body, response in zip((payload, rival), responses, strict=True):
        if response.status_code == 200:
            result = verify_result(response.json, body, SIGNING_KEY)
            assert result["charge_id"] == stored.id
            assert result["amount_cents"] == stored.amount_cents
    winner = payload if responses[0].status_code == 200 else rival
    assert charge(app, winner).json == next(r.json for r in responses if r.status_code == 200)


@contextmanager
def gateway_server(gateway):
    with make_server("127.0.0.1", 0, gateway, threaded=True) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)


@pytest.fixture
def checkout_with_gateway(world, pg_gateway):
    app = world["app"]
    del app.extensions["checkout_ports"]
    records = []
    app.extensions["audit_logger"] = SimpleNamespace(
        info=lambda message: records.append(json.loads(message))
    )
    with gateway_server(pg_gateway[0]) as url:
        app.config.update(GATEWAY_URL=url, GATEWAY_API_TOKEN=TOKEN, PAYMENT_SIGNING_KEY=SIGNING_KEY)
        yield {**world, "audit_records": records}


def submit(client, token, payload):
    return client.post("/api/checkout", json=payload, headers={"X-CSRFToken": token})


def retire(client, token, payload):
    return client.post(
        "/api/checkout/retire",
        json={"idempotency_key": payload["idempotency_key"]},
        headers={"X-CSRFToken": token},
    )


def checkout_attempt(session, payload):
    return session.scalars(
        select(CheckoutAttempt).where(CheckoutAttempt.idempotency_key == payload["idempotency_key"])
    ).one()


@pytest.mark.parametrize("creator_retires", [True, False])
def test_real_gateway_peer_waits_on_creator_lease(
    checkout_with_gateway, pg_gateway, monkeypatch, creator_retires
):
    world = checkout_with_gateway
    app = world["app"]
    email = world["buyers"][0]
    product_id = world["plenty"][0]
    payload = _payload(product_id)
    creator = _client(app, email)
    peer = _client(app, email)
    entered, release = Event(), Event()
    lock_actor = checkout_service._lock_actor
    with app.app_context():
        engine = db.engine

    def pause_creator(session, buyer_id):
        entered.set()
        assert release.wait(20), "the test did not release the creator"
        if creator_retires:
            raise ConflictError("Injected pre-dispatch failure")
        return lock_actor(session, buyer_id)

    monkeypatch.setattr(checkout_service, "_lock_actor", pause_creator)
    if not creator_retires:
        monkeypatch.setattr(checkout_service, "LEASE_WAIT_SECONDS", 0.5)
    with ThreadPoolExecutor(max_workers=2) as executor:
        creator_response = executor.submit(submit, *creator, payload)
        try:
            assert entered.wait(10), "the creator did not acquire the attempt lock"
            start = monotonic()
            peer_response = executor.submit(submit, *peer, payload)
            if creator_retires:
                assert _wait_for_attempt_lock_waiter(engine), "the peer did not wait on the row"
            else:
                duplicate = peer_response.result(timeout=5)
                assert monotonic() - start < 5
                assert duplicate.status_code == 409
                assert duplicate.json["error"]["details"] == {"payment_attempted": True}
                assert stored_charges(pg_gateway) == []
        finally:
            release.set()
        first = creator_response.result(timeout=15)
        duplicate = peer_response.result(timeout=15)

    monkeypatch.setattr(checkout_service, "_lock_actor", lock_actor)
    if creator_retires:
        assert first.status_code == 409
        assert first.json["error"]["details"] == {
            "payment_attempted": False,
            "checkout_retired": True,
        }
        assert duplicate.status_code == 409
        assert duplicate.json["error"]["code"] == "checkout_retired"
        assert retire(*peer, payload).json == {"checkout_retired": True}
        assert submit(*peer, payload).json["error"]["code"] == "checkout_retired"
        assert pg_gateway[0].extensions["test_charge_requests"] == []
        with app.app_context():
            attempt = checkout_attempt(db.session, payload)
            assert attempt.retired_at is not None and attempt.lease_token is None
            assert attempt.order_id is None
        assert submit(*creator, _payload(product_id)).status_code == 201
    else:
        assert first.status_code == 201
        replay = submit(*peer, payload)
        assert replay.status_code == 200 and replay.json["replayed"] is True
    assert len(stored_charges(pg_gateway)) == 1
    assert len(pg_gateway[0].extensions["test_charge_requests"]) == 1


def test_real_gateway_takeover_fences_retirement_after_peer_charge(
    checkout_with_gateway, pg_gateway, monkeypatch
):
    world = checkout_with_gateway
    app = world["app"]
    email = world["buyers"][0]
    product_id = world["plenty"][0]
    payload = _payload(product_id)
    creator = _client(app, email)
    peer = _client(app, email)
    with app.app_context():
        engine = db.engine
        db.session.get(Product, product_id).stock = 0
        db.session.commit()
    original_retire = checkout_service._retire
    peer_responses = []

    def fail_after_charge(*args):
        raise ConflictError("Injected post-dispatch rollback")

    def takeover_then_retire(session, attempt_id, lease_token):
        # The creator has rolled back and is about to retire. Set the persisted lease
        # to expired and restore stock so the independent peer can take over and charge.
        with Session(engine) as other:
            attempt = other.get(CheckoutAttempt, attempt_id)
            assert attempt.lease_token == lease_token
            attempt.lease_expires_at = utcnow() - timedelta(seconds=1)
            other.get(Product, product_id).stock = 50
            other.commit()
        with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=1) as executor:
            patch.setattr(inventory, "decrement_stock", fail_after_charge)
            peer_responses.append(executor.submit(submit, *peer, payload).result(timeout=15))
        return original_retire(session, attempt_id, lease_token)

    monkeypatch.setattr(checkout_service, "_retire", takeover_then_retire)
    original_response = submit(*creator, payload)
    (peer_response,) = peer_responses
    for response in (original_response, peer_response):
        assert response.status_code == 409
        assert response.json["error"]["code"] == "conflict"
        assert response.json["error"]["details"] == {"payment_attempted": True}
    # A guard can still say that this request did not dispatch, even though the peer did.
    # The browser contract requires proof in addition to this flag to release the key.
    guard_rejection = submit(*creator, {**payload, "items": []})
    assert guard_rejection.status_code == 422
    assert guard_rejection.json["error"]["details"] == {"payment_attempted": False}
    retirement = retire(*creator, payload)
    assert retirement.status_code == 409
    assert retirement.json.get("checkout_retired") is None
    assert "checkout_retired" not in retirement.json["error"].get("details", {})
    corrected = submit(*creator, {**payload, "shipping_address": "Changed street"})
    assert corrected.status_code == 409
    assert corrected.json["error"]["details"] == {"payment_attempted": True}
    (charge_row,) = stored_charges(pg_gateway)
    (unrecorded,) = [row for row in world["audit_records"] if row["event"] == "payment_unrecorded"]
    assert unrecorded["charge_id"] == charge_row.id
    assert unrecorded["request_id"] == peer_response.headers["X-Request-ID"]
    assert pg_gateway[0].extensions["test_charge_requests"] == [charge_row.idempotency_key]
    with app.app_context():
        attempt = checkout_attempt(db.session, payload)
        assert attempt.retired_at is None and attempt.lease_token is None
        assert attempt.lease_expires_at is None and attempt.order_id is None
        assert db.session.scalar(select(Payment).where(Payment.charge_id == charge_row.id)) is None
    recovered = submit(*creator, payload)
    assert recovered.status_code == 201
    with app.app_context():
        payment = db.session.scalars(
            select(Payment).where(Payment.charge_id == charge_row.id)
        ).one()
        assert payment.order_id == recovered.json["order"]["id"]
        assert db.session.get(Product, product_id).stock == 49
    assert len(stored_charges(pg_gateway)) == 1
    assert pg_gateway[0].extensions["test_charge_requests"] == [charge_row.idempotency_key] * 2


def test_failed_retirement_leaves_real_gateway_retry_recoverable(checkout_with_gateway, pg_gateway):
    world = checkout_with_gateway
    app = world["app"]
    product_id = world["plenty"][0]
    payload = _payload(product_id)
    client = _client(app, world["buyers"][0])
    with app.app_context():
        engine = db.engine
        db.session.get(Product, product_id).stock = 0
        db.session.commit()

    def fail_retirement_update(conn, cursor, sql, params, context, executemany):
        if sql.startswith("UPDATE checkout_attempts") and "retired_at=" in sql:
            raise OperationalError(None, None, RuntimeError("Injected retirement write failure"))

    event.listen(engine, "before_cursor_execute", fail_retirement_update)
    try:
        rejected = submit(*client, payload)
    finally:
        event.remove(engine, "before_cursor_execute", fail_retirement_update)
    assert rejected.status_code == 409
    assert rejected.json["error"]["details"] == {"payment_attempted": True}
    assert pg_gateway[0].extensions["test_charge_requests"] == []
    with app.app_context():
        attempt = checkout_attempt(db.session, payload)
        assert attempt.retired_at is None and attempt.lease_token is None
        assert attempt.lease_expires_at is None
        db.session.get(Product, product_id).stock = 50
        db.session.commit()
    assert submit(*client, payload).status_code == 201
    assert len(stored_charges(pg_gateway)) == 1


@pytest.mark.parametrize("approved", [True, False])
def test_checkout_persists_signed_outcome_over_http(checkout_with_gateway, pg_gateway, approved):
    world = checkout_with_gateway
    app = world["app"]
    product_id = world["plenty"][0]
    client, token = _client(app, world["buyers"][0])
    payload = _payload(
        product_id,
        coupon_code=world["coupon"],
        test_card_label="TEST-APPROVE" if approved else "TEST-DECLINE",
    )
    first = submit(client, token, payload)
    replay = submit(client, token, payload)
    assert (first.status_code, replay.status_code) == (201, 200)
    assert first.json["order"] == replay.json["order"]
    assert replay.json["replayed"] is True
    order = first.json["order"]
    assert order["status"] == ("Paid" if approved else "Failed")
    (charge_row,) = stored_charges(pg_gateway)
    (payment_event,) = [row for row in world["audit_records"] if row["event"] == "payment"]
    assert payment_event["charge_id"] == charge_row.id
    assert payment_event["payment_status"] == charge_row.status
    assert payment_event["amount_cents"] == charge_row.amount_cents
    assert payment_event["request_id"] == first.headers["X-Request-ID"]
    assert "signature" not in first.json and "request_hash" not in order
    with app.app_context():
        payment = db.session.scalars(select(Payment).where(Payment.order_id == order["id"])).one()
        coupon = db.session.scalars(select(Coupon).where(Coupon.code == world["coupon"])).one()
        assert payment.charge_id == charge_row.id
        assert payment.status == charge_row.status == ("Approved" if approved else "Declined")
        assert payment.amount_cents == charge_row.amount_cents == 900
        assert db.session.get(Product, product_id).stock == 50 - int(approved)
        assert coupon.uses_count == int(approved)


@pytest.mark.parametrize("kind", ["same_key", "last_unit", "last_coupon", "per_buyer_coupon"])
def test_checkout_races_using_real_gateway(checkout_with_gateway, pg_gateway, kind):
    world = checkout_with_gateway
    app = world["app"]
    buyer, rival = world["buyers"]
    product_id = world["last_unit"] if kind == "last_unit" else world["plenty"][0]
    coupon_code = {
        "last_coupon": world["coupon"],
        "per_buyer_coupon": world["per_buyer_coupon"],
    }.get(kind)
    payload = _payload(product_id)
    rival_payload = _payload(product_id)
    if coupon_code:
        payload["coupon_code"] = coupon_code
        rival_payload = _payload(world["plenty"][1], coupon_code=coupon_code)
    if kind == "same_key":
        rival_payload = payload
    if kind in {"same_key", "per_buyer_coupon"}:
        rival = buyer

    results = _race(app, [(buyer, payload), (rival, rival_payload)])
    assert sorted(status for status, _ in results) == (
        [200, 201] if kind == "same_key" else [201, 409]
    )
    order = next(body["order"] for status, body in results if status == 201)
    order_id = order["id"]
    if kind == "same_key":
        assert next(body["order"]["id"] for status, body in results if status == 200) == order_id
    (charge_row,) = stored_charges(pg_gateway)
    with app.app_context():
        assert db.session.get(Order, order_id).status == "Paid"
        payment = db.session.scalars(select(Payment).where(Payment.order_id == order_id)).one()
        assert payment.charge_id == charge_row.id
        if coupon_code:
            winner = order["items"][0]["product_id"]
            for item_id in world["plenty"]:
                assert db.session.get(Product, item_id).stock == 50 - int(item_id == winner)
        else:
            assert db.session.get(Product, product_id).stock == (0 if kind == "last_unit" else 49)
        coupon = db.session.scalars(
            select(Coupon).where(Coupon.code == (coupon_code or world["coupon"]))
        ).one()
        assert coupon.uses_count == int(bool(coupon_code))


@pytest.mark.parametrize("retry_kind", ["unchanged", "changed_checkout", "concurrent", "price"])
def test_checkout_retry_after_marketplace_rollback(
    checkout_with_gateway, pg_gateway, monkeypatch, retry_kind
):
    world = checkout_with_gateway
    app = world["app"]
    product_id = world["plenty"][0]
    client, token = _client(app, world["buyers"][0])
    payload = _payload(product_id, coupon_code=world["coupon"])
    parsed = parse_checkout_request(payload)
    fingerprint = request_fingerprint(parsed)

    def fail_after_charge(*args):
        raise RuntimeError("Injected marketplace failure after charge")

    with monkeypatch.context() as patch:
        patch.setattr(inventory, "decrement_stock", fail_after_charge)
        with pytest.raises(RuntimeError, match="Injected marketplace failure"):
            submit(client, token, payload)

    (original_charge,) = stored_charges(pg_gateway)
    (unrecorded,) = [row for row in world["audit_records"] if row["event"] == "payment_unrecorded"]
    assert unrecorded["charge_id"] == original_charge.id
    assert unrecorded["reason"] == "post_charge_rollback"
    assert unrecorded["payment_status"] == original_charge.status == "Approved"
    assert unrecorded["amount_cents"] == original_charge.amount_cents == 900
    assert unrecorded["currency"] == original_charge.currency
    assert payload["shipping_address"] not in json.dumps(unrecorded)
    assert not any(row["event"] == "payment" for row in world["audit_records"])
    with app.app_context():
        attempt = db.session.scalars(
            select(CheckoutAttempt).where(CheckoutAttempt.idempotency_key == parsed.idempotency_key)
        ).one()
        assert attempt.request_hash == fingerprint and attempt.order_id is None
        assert unrecorded["actor_id"] == attempt.buyer_id
        assert original_charge.idempotency_key == gateway_idempotency_key(
            attempt.buyer_id, parsed.idempotency_key, fingerprint
        )
        assert (
            db.session.scalar(select(Payment).where(Payment.charge_id == original_charge.id))
            is None
        )
        stored_product = db.session.get(Product, product_id)
        assert stored_product.stock == 50
        if retry_kind == "price":
            stored_product.price_cents += 10
            db.session.commit()

    calls = pg_gateway[0].extensions["test_charge_requests"]
    assert len(calls) == 1
    if retry_kind == "changed_checkout":
        for change in (
            {"shipping_address": "Another street"},
            {"items": [{"product_id": world["plenty"][1], "quantity": 1}]},
        ):
            rejected = submit(client, token, {**payload, **change})
            assert rejected.status_code == 409
            assert rejected.json["error"]["details"]["payment_attempted"] is True
        assert len(calls) == 1
    if retry_kind == "concurrent":
        email = world["buyers"][0]
        results = _race(app, [(email, payload), (email, payload)])
        assert sorted(status for status, _ in results) == [200, 201]
        assert len({body["order"]["id"] for _, body in results}) == 1
    else:
        replay = submit(client, token, payload)
        assert replay.status_code == (409 if retry_kind == "price" else 201)
    assert calls == [original_charge.idempotency_key] * 2
    (retained_charge,) = stored_charges(pg_gateway)
    assert retained_charge.id == original_charge.id
    if retry_kind != "price":
        final = submit(client, token, payload)
        assert final.status_code == 200 and final.json["replayed"] is True
    with app.app_context():
        payment = db.session.scalar(select(Payment).where(Payment.charge_id == original_charge.id))
        if retry_kind == "price":
            assert payment is None
            assert replay.json["error"]["code"] == "conflict"
            assert replay.json["error"]["details"]["payment_attempted"] is True
            (rejection,) = [
                row for row in world["audit_records"] if row["event"] == "payment_rejected"
            ]
            assert rejection["reason"] == "gateway_key_conflict"
            assert rejection["request_id"] == replay.headers["X-Request-ID"]
        else:
            assert payment.order_id == final.json["order"]["id"]
            assert len([row for row in world["audit_records"] if row["event"] == "payment"]) == 1
        assert db.session.get(Product, product_id).stock == 50 - int(retry_kind != "price")
        coupon = db.session.scalars(select(Coupon).where(Coupon.code == world["coupon"])).one()
        assert coupon.uses_count == int(retry_kind != "price")
    assert len(calls) == 2


def test_real_payment_shipping_and_buyer_delivery(checkout_with_gateway, pg_gateway):
    world = checkout_with_gateway
    app = world["app"]
    product_id = world["plenty"][0]
    buyer, buyer_token = _client(app, world["buyers"][0])
    with app.app_context():
        seller_email = db.session.get(User, db.session.get(Product, product_id).seller_id).email
    seller, seller_token = _client(app, seller_email)
    checkout = submit(buyer, buyer_token, _payload(product_id))
    assert checkout.status_code == 201
    assert checkout.json["order"]["status"] == "Paid"
    order_id = checkout.json["order"]["id"]
    tracking = "INTEGRATION-TRACKING"
    shipped = seller.post(
        f"/api/seller/orders/{order_id}/ship",
        json={"tracking_number": tracking},
        headers={"X-CSRFToken": seller_token},
    )
    assert shipped.status_code == 200
    assert shipped.json["order"]["status"] == "Shipped"
    delivered = buyer.post(
        f"/api/buyer/orders/{order_id}/deliver", json={}, headers={"X-CSRFToken": buyer_token}
    )
    assert delivered.status_code == 200
    assert delivered.json["order"]["status"] == "Delivered"
    assert delivered.json["order"]["tracking_number"] == tracking
    assert buyer.get(f"/api/buyer/orders/{order_id}").json["order"]["status"] == "Delivered"
    assert buyer.get("/orders").status_code == 200
    (charge_row,) = stored_charges(pg_gateway)
    with app.app_context():
        payment = db.session.scalars(select(Payment).where(Payment.order_id == order_id)).one()
        assert payment.charge_id == charge_row.id and payment.status == "Approved"
        assert db.session.get(Order, order_id).status == "Delivered"


def test_checkout_rejects_a_modified_response_from_real_gateway(checkout_with_gateway, pg_gateway):
    gateway, _ = pg_gateway

    @gateway.after_request
    def modify_payment_response(response):
        if request.path == "/api/charges" and response.status_code == 200:
            envelope = response.get_json()
            envelope["payment"]["amount_cents"] += 1
            response.set_data(gateway.json.dumps(envelope))
        return response

    world = checkout_with_gateway
    app = world["app"]
    product_id = world["plenty"][0]
    client, token = _client(app, world["buyers"][0])
    response = submit(client, token, _payload(product_id, coupon_code=world["coupon"]))
    assert response.status_code == 502
    assert not any(row["event"] == "payment" for row in world["audit_records"])
    (rejection,) = [row for row in world["audit_records"] if row["event"] == "payment_rejected"]
    assert rejection["request_id"] == response.headers["X-Request-ID"]
    assert rejection["reason"] == "verification_failed"
    (charge_row,) = stored_charges(pg_gateway)
    with app.app_context():
        assert db.session.get(Product, product_id).stock == 50
        coupon = db.session.scalars(select(Coupon).where(Coupon.code == world["coupon"])).one()
        assert coupon.uses_count == 0
        assert db.session.scalar(select(Payment).where(Payment.charge_id == charge_row.id)) is None
        assert (
            db.session.scalar(select(OrderItem).where(OrderItem.product_id == product_id)) is None
        )


def test_checkout_rejects_redirect_over_http_without_reading_its_body(
    checkout_with_gateway, pg_gateway, monkeypatch
):
    gateway, _ = pg_gateway
    upstream_paths = []
    redirect_body_reads = []

    @gateway.after_request
    def redirect_charge_response(response):
        upstream_paths.append(request.path)
        if request.path == "/api/charges" and response.status_code == 200:
            response.status_code = 307
            response.headers["Location"] = "/healthz"
            response.set_data(b"x" * (MAX_RESPONSE_BYTES + 1))
        return response

    iter_content = requests.Response.iter_content

    def observe_body_read(response, *args, **kwargs):
        if response.status_code == 307:
            redirect_body_reads.append(True)
        return iter_content(response, *args, **kwargs)

    monkeypatch.setattr(requests.Response, "iter_content", observe_body_read)
    world = checkout_with_gateway
    client, token = _client(world["app"], world["buyers"][0])
    response = submit(client, token, _payload(world["plenty"][0]))
    assert response.status_code == 502
    assert upstream_paths == ["/api/charges"]
    assert redirect_body_reads == []
