"""Real PostgreSQL races for unused-key retirement; test-only gateway."""

import threading

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace.models import CheckoutAttempt, User, db
from marketplace.services.errors import ConflictError
from tests import checkout_fakes
from tests.test_checkout_postgres import _client, _payload, _wait_for_lock_waiter
from tests.test_checkout_postgres import world as world

pytestmark = pytest.mark.postgres


def _post(client, token, payload, retire=False):
    return client.post(
        "/api/checkout/retire" if retire else "/api/checkout",
        json={"idempotency_key": payload["idempotency_key"]} if retire else payload,
        headers={"X-CSRFToken": token},
    )


@pytest.mark.parametrize("repeat", range(3))
def test_missing_key_retirement_races_checkout_without_losing_a_charge(world, repeat):
    app, gateway = world["app"], world["gateway"]
    payload = _payload(world["plenty"][0])
    clients = [_client(app, world["buyers"][0]) for _ in range(2)]
    start = threading.Barrier(2)
    results, failures = {}, []

    def run(name, client, token, retire):
        try:
            start.wait(timeout=10)
            results[name] = _post(client, token, payload, retire=retire)
        except BaseException as exc:
            failures.append(exc)

    threads = [
        threading.Thread(target=run, args=(name, *clients[index], retiring))
        for index, (name, retiring) in enumerate([("checkout", False), ("retire", True)])
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert all(not thread.is_alive() for thread in threads)
    assert not failures, failures
    assert set(results) == {"checkout", "retire"}
    if results["retire"].status_code == 200:
        assert results["checkout"].status_code == 409 and gateway.calls == 0
        assert _post(*clients[0], payload).status_code == 409
        assert gateway.calls == 0
    else:
        assert results["retire"].status_code == 409
        assert results["checkout"].status_code == 201 and gateway.calls == 1
        assert _post(*clients[0], payload).status_code == 200
        assert gateway.calls == 1


@pytest.mark.parametrize("rollback", [False, True])
def test_retirement_waiting_on_a_charged_peer_never_reports_success(world, rollback):
    app, gateway = world["app"], world["gateway"]
    payload = _payload(world["plenty"][0])
    checkout_client, checkout_token = _client(app, world["buyers"][0])
    retire_client, retire_token = _client(app, world["buyers"][0])
    charged, release = threading.Event(), threading.Event()
    results, failures = {}, []
    with app.app_context():
        engine = db.engine

    def charge(request):
        payment = gateway.charge_gateway(request)
        charged.set()
        assert release.wait(20)
        return payment

    def fail(*args):
        raise ConflictError("Simulated rollback after charge")

    overrides = {"charge_gateway": charge}
    if rollback:
        overrides["decrement_stock"] = fail
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway, **overrides)

    def run(name, client, token, retire):
        try:
            results[name] = _post(client, token, payload, retire=retire)
        except BaseException as exc:
            failures.append(exc)

    creator = threading.Thread(
        target=run, args=("checkout", checkout_client, checkout_token, False)
    )
    closer = threading.Thread(target=run, args=("retire", retire_client, retire_token, True))
    creator.start()
    try:
        assert charged.wait(10)
        closer.start()
        assert _wait_for_lock_waiter(engine)
    finally:
        release.set()
        creator.join(timeout=30)
        if closer.ident is not None:
            closer.join(timeout=30)
    assert not creator.is_alive() and not closer.is_alive()
    assert not failures, failures
    assert results["checkout"].status_code == (409 if rollback else 201)
    assert results["retire"].status_code == 409
    assert len(gateway.charges) == 1
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    assert _post(checkout_client, checkout_token, payload).status_code == (201 if rollback else 200)
    assert len(gateway.charges) == 1


@pytest.mark.parametrize("change", ["version", "role"])
def test_retirement_rechecks_actor_after_waiting_on_postgres(world, change):
    app = world["app"]
    client, token = _client(app, world["buyers"][0])
    payload = _payload(world["plenty"][0])
    results, failures = [], []
    with app.app_context():
        engine = db.engine
        buyer_id = db.session.scalar(select(User.id).where(User.email == world["buyers"][0]))

    def retire():
        try:
            results.append(_post(client, token, payload, retire=True))
        except BaseException as exc:
            failures.append(exc)

    thread = threading.Thread(target=retire)
    with Session(engine) as blocker:
        user = blocker.scalar(select(User).where(User.id == buyer_id).with_for_update())
        thread.start()
        try:
            assert _wait_for_lock_waiter(engine)
            if change == "version":
                user.session_version += 1
            else:
                user.is_buyer = False
                user.is_finance = True
            blocker.commit()
        finally:
            blocker.rollback()
            thread.join(timeout=30)
    assert not thread.is_alive()
    assert not failures, failures
    assert len(results) == 1 and results[0].status_code == 403
    with app.app_context():
        assert (
            db.session.scalar(
                select(CheckoutAttempt.id).where(CheckoutAttempt.buyer_id == buyer_id)
            )
            is None
        )
