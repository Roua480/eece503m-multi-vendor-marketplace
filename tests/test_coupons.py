"""Coupon service, Finance APIs and coupon preview tests (Mhamad).

SQLite proves rules, money, input handling, authorization and audit behavior. Row-lock
races use the real module in tests/test_checkout_postgres.py and test_coupons_postgres.py.
Fixed clocks are used for every validity-boundary case (ACCEPTANCE.md A12).
"""

import json
import uuid
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from sqlalchemy import event, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from marketplace import auth
from marketplace.models import Coupon, CouponUse, Order, Payment, Product, User, db
from marketplace.services.contracts import CouponQuote
from marketplace.services.coupons import (
    INVALID_COUPON,
    parse_coupon_definition,
    quote_coupon,
    redeem_coupon,
)
from marketplace.services.errors import ConflictError, ValidationError
from tests import checkout_fakes
from tests.checkout_fakes import FakeGateway
from tests.conftest import csrf, login
from tests.test_checkout import _conforms

T0 = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
T1 = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
MICRO = timedelta(microseconds=1)
SPEC = yaml.safe_load(Path("docs/openapi.yaml").read_text(encoding="utf-8"))
SCHEMAS = SPEC["components"]["schemas"]


@pytest.fixture
def audit(app):
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    return records


@pytest.fixture
def ids(app):
    with app.app_context():
        users = {u.seed_key: u.id for u in db.session.scalars(select(User))}
        products = {p.name: p.id for p in db.session.scalars(select(Product))}
        return {**users, **products}


@pytest.fixture
def gateway(app):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)  # Real coupon module.
    return gateway


def add_coupon(app, code, kind="percentage", value=10, *, max_uses=100, start=None, end=None):
    """Defaults to a window around the real clock; boundary tests pass T0/T1 explicitly."""
    now = datetime.now(UTC)
    start = start or now - timedelta(days=1)
    end = end or now + timedelta(days=30)
    with app.app_context():
        finance = db.session.scalar(select(User).where(User.seed_key == "finance"))
        coupon = Coupon(
            code=code,
            type=kind,
            value=value,
            valid_from=start,
            valid_until=end,
            max_uses=max_uses,
            created_by=finance.id,
        )
        db.session.add(coupon)
        db.session.commit()
        return coupon.id


def add_product(app, seller_key, name, price_cents, stock=10):
    with app.app_context():
        seller = db.session.scalar(select(User).where(User.seed_key == seller_key))
        product = Product(
            seller_id=seller.id,
            name=name,
            description="Coupon test product.",
            price_cents=price_cents,
            stock=stock,
            status="Published",
        )
        db.session.add(product)
        db.session.commit()
        return product.id


def add_seller(app, demo_hash):
    with app.app_context():
        seller = User(
            full_name="Second Seller",
            email="second-seller@demo.local",
            phone="123",
            password_hash=demo_hash,
            is_seller=True,
            seller_verified=True,
            store_name="Second Store",
            seed_key="second",
        )
        db.session.add(seller)
        db.session.commit()


def add_order(session, buyer_id, seller_id, status="Paid", total=1000):
    order = Order(
        buyer_id=buyer_id,
        seller_id=seller_id,
        status=status,
        shipping_address="Not for Finance or logs",
        subtotal_cents=total,
        discount_cents=0,
        total_cents=total,
    )
    session.add(order)
    session.flush()
    return order.id


def count(app, model, *criteria):
    with app.app_context():
        return db.session.scalar(select(func.count()).select_from(model).where(*criteria))


def uses(app, code):
    with app.app_context():
        return db.session.scalar(select(Coupon.uses_count).where(Coupon.code == code))


# ---------------------------------------------------------------- quote_coupon rules


def quote(app, code, buyer_id, subtotal, now=None, lock=False):
    now = now or datetime.now(UTC)
    with app.app_context():
        return quote_coupon(db.session(), code, buyer_id, subtotal, lock=lock, now=now)


def test_no_code_means_no_coupon_and_no_discount(app, ids):
    assert quote(app, None, ids["buyer"], 5000) == CouponQuote(None, 0)


@pytest.mark.parametrize(
    "now,valid",
    [
        (T0 - MICRO, False),  # One microsecond before valid_from.
        (T0, True),  # valid_from itself is inside the window.
        (T1 - MICRO, True),
        (T1, False),  # valid_until is exclusive.
        (T0.astimezone(timezone(timedelta(hours=3))), True),  # Same instant, other offset.
        (T1.astimezone(timezone(timedelta(hours=-5))), False),
    ],
)
def test_validity_window_is_inclusive_start_exclusive_end_in_utc(app, ids, now, valid):
    coupon_id = add_coupon(app, "WINDOW10", start=T0, end=T1)
    if valid:
        assert quote(app, "WINDOW10", ids["buyer"], 2000, now=now) == CouponQuote(coupon_id, 200)
    else:
        with pytest.raises(ValidationError, match=INVALID_COUPON):
            quote(app, "WINDOW10", ids["buyer"], 2000, now=now)


def test_naive_clock_is_refused(app, ids):
    add_coupon(app, "NAIVE10", start=T0, end=T1)
    with pytest.raises(TypeError):
        quote(app, "NAIVE10", ids["buyer"], 2000, now=datetime(2026, 11, 2, 12, 0))


def test_unknown_and_expired_codes_give_the_same_answer(app, ids):
    now = datetime.now(UTC)
    add_coupon(app, "PAST10", start=now - timedelta(days=30), end=now - timedelta(days=1))
    with pytest.raises(ValidationError) as unknown:
        quote(app, "NOSUCHCODE", ids["buyer"], 2000)
    with pytest.raises(ValidationError) as expired:
        quote(app, "PAST10", ids["buyer"], 2000)
    assert str(unknown.value) == str(expired.value) == INVALID_COUPON


@pytest.mark.parametrize("code", ["  window10 ", "Window10", "WINDOW10"])
def test_codes_are_normalized_like_checkout(app, ids, code):
    coupon_id = add_coupon(app, "WINDOW10")
    assert quote(app, code, ids["buyer"], 2000).coupon_id == coupon_id


@pytest.mark.parametrize("code", ["", "BAD CODE", "ÄÖÜ", "X" * 41, 5, ["WELCOME10"]])
def test_malformed_codes_are_rejected(app, ids, code):
    with pytest.raises(ValidationError):
        quote(app, code, ids["buyer"], 2000)


@pytest.mark.parametrize(
    "subtotal,percent,discount",
    [
        (1005, 10, 101),  # 100.5 rounds half UP.
        (1004, 10, 100),  # 100.4 rounds down.
        (1025, 10, 103),  # 102.5 -> 103 (banker's rounding would give 102).
        (1, 50, 1),  # 0.5 cent rounds up to one cent.
        (2000, 100, 2000),  # 100% never exceeds the subtotal.
        (0, 10, 0),
    ],
)
def test_percentage_discount_rounds_half_up_to_the_cent(app, ids, subtotal, percent, discount):
    add_coupon(app, "PCT", value=percent)
    assert quote(app, "PCT", ids["buyer"], subtotal).discount_cents == discount


@pytest.mark.parametrize("subtotal,discount", [(2000, 500), (500, 500), (300, 300), (0, 0)])
def test_fixed_discount_is_capped_at_the_subtotal(app, ids, subtotal, discount):
    add_coupon(app, "FIXED", kind="fixed", value=500)
    assert quote(app, "FIXED", ids["buyer"], subtotal).discount_cents == discount


@pytest.mark.parametrize("subtotal", [-1, True, 10.0, "2000", 9_000_000_000_001])
def test_invalid_subtotals_are_rejected(app, ids, subtotal):
    add_coupon(app, "PCT")
    with pytest.raises(ValidationError):
        quote(app, "PCT", ids["buyer"], subtotal)


def test_global_cap_and_once_per_buyer_are_checked_in_the_quote(app, ids):
    coupon_id = add_coupon(app, "TWICE", kind="fixed", value=100, max_uses=2)
    with app.app_context():
        session = db.session()
        order = add_order(session, ids["buyer"], ids["seller"])
        redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], order)
        session.commit()
    with pytest.raises(ConflictError, match="already used"):
        quote(app, "TWICE", ids["buyer"], 2000)
    # Another buyer may still use it until the global cap is reached.
    assert quote(app, "TWICE", ids["unverified"], 2000).coupon_id == coupon_id
    with app.app_context():
        session = db.session()
        order = add_order(session, ids["unverified"], ids["seller"])
        redeem_coupon(session, CouponQuote(coupon_id, 100), ids["unverified"], order)
        session.commit()
        third = User(full_name="Third", email="third@demo.local", phone="1", password_hash="x")
        session.add(third)
        session.commit()
        third_id = third.id
    with pytest.raises(ConflictError, match="no remaining uses"):
        quote(app, "TWICE", third_id, 2000)


def test_locked_quote_reloads_the_current_row(app, ids):
    coupon_id = add_coupon(app, "FRESH", kind="fixed", value=100, max_uses=1)
    with app.app_context():
        session = db.session()
        stale = session.get(Coupon, coupon_id)
        assert stale.uses_count == 0
        # Another transaction used the coupon after this session cached the row.
        with db.engine.begin() as connection:
            connection.execute(
                Coupon.__table__.update().where(Coupon.id == coupon_id).values(uses_count=1)
            )
        with pytest.raises(ConflictError):
            quote_coupon(session, "FRESH", ids["buyer"], 2000, lock=True, now=datetime.now(UTC))


# ---------------------------------------------------------------- redeem_coupon


def test_redeem_records_one_use_without_committing(app, ids):
    coupon_id = add_coupon(app, "REDEEM", kind="fixed", value=100)
    with app.app_context():
        session = db.session()
        order = add_order(session, ids["buyer"], ids["seller"])
        redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], order)
        session.refresh(session.get(Coupon, coupon_id))
        assert session.get(Coupon, coupon_id).uses_count == 1
        assert session.in_transaction()
        session.rollback()  # The caller decides: nothing was committed by the helper.
    assert uses(app, "REDEEM") == 0
    assert count(app, CouponUse) == 0


def test_redeem_refuses_beyond_the_global_cap(app, ids):
    coupon_id = add_coupon(app, "CAPPED", kind="fixed", value=100, max_uses=1)
    with app.app_context():
        session = db.session()
        session.get(Coupon, coupon_id).uses_count = 1
        session.commit()
        order = add_order(session, ids["buyer"], ids["seller"])
        with pytest.raises(ConflictError):
            redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], order)
        session.rollback()
    assert uses(app, "CAPPED") == 1 and count(app, CouponUse) == 0


def test_redeem_refuses_a_second_use_by_the_same_buyer(app, ids):
    coupon_id = add_coupon(app, "ONCE", kind="fixed", value=100)
    with app.app_context():
        session = db.session()
        first = add_order(session, ids["buyer"], ids["seller"])
        redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], first)
        session.commit()
        second = add_order(session, ids["buyer"], ids["seller"])
        with pytest.raises(ConflictError, match="already used"):
            redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], second)
        session.rollback()
    assert uses(app, "ONCE") == 1 and count(app, CouponUse) == 1


@pytest.mark.parametrize(
    "bad_quote", [CouponQuote(None, 0), CouponQuote("x", -1), CouponQuote("x", True), None]
)
def test_redeem_needs_a_real_quote(app, ids, bad_quote):
    with app.app_context(), pytest.raises(RuntimeError):
        redeem_coupon(db.session(), bad_quote, ids["buyer"], "order")


def test_redemption_is_audited_only_after_commit(app, ids, audit):
    coupon_id = add_coupon(app, "AUDITED", kind="fixed", value=250)
    with app.app_context():
        session = db.session()
        order = add_order(session, ids["buyer"], ids["seller"])
        redeem_coupon(session, CouponQuote(coupon_id, 250), ids["buyer"], order)
        assert [r for r in audit if r["event"] == "coupon_redeemed"] == []
        session.rollback()
        assert [r for r in audit if r["event"] == "coupon_redeemed"] == []
        # A later unrelated commit must not emit the rolled-back redemption.
        add_order(session, ids["buyer"], ids["seller"])
        session.commit()
        assert [r for r in audit if r["event"] == "coupon_redeemed"] == []
        order = add_order(session, ids["buyer"], ids["seller"])
        redeem_coupon(session, CouponQuote(coupon_id, 250), ids["buyer"], order)
        session.commit()
    [event] = [r for r in audit if r["event"] == "coupon_redeemed"]
    assert event["actor_id"] == ids["buyer"]
    assert (event["resource_type"], event["resource_id"]) == ("Coupon", coupon_id)
    assert event["resource_ids"] == [order]
    assert (event["amount_cents"], event["currency"]) == (250, "USD")


def test_savepoints_do_not_decide_the_redemption_audit(app, ids, audit):
    """A released SAVEPOINT is not a commit, and a rolled-back one is not a rollback."""
    coupon_id = add_coupon(app, "SAVEPOINT", kind="fixed", value=100)

    def redeemed():
        return [r for r in audit if r["event"] == "coupon_redeemed"]

    with app.app_context():
        session = db.session()
        order = add_order(session, ids["buyer"], ids["seller"])
        redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], order)
        session.begin_nested().commit()
        assert redeemed() == []  # Outer transaction still open.
        session.rollback()
        assert redeemed() == [] and uses(app, "SAVEPOINT") == 0
        order = add_order(session, ids["buyer"], ids["seller"])
        redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], order)
        session.begin_nested().rollback()  # Unrelated savepoint; the redemption stays.
        session.commit()
    assert [event["resource_ids"] for event in redeemed()] == [[order]]
    assert uses(app, "SAVEPOINT") == 1


def test_redemption_undone_by_a_savepoint_is_not_audited(app, ids, audit):
    """The outer commit must not log a use that a SAVEPOINT rollback already undid."""
    coupon_id = add_coupon(app, "UNDONE", kind="fixed", value=100)

    def redeemed():
        return [r["resource_ids"] for r in audit if r["event"] == "coupon_redeemed"]

    with app.app_context():
        session = db.session()
        order = add_order(session, ids["buyer"], ids["seller"])
        savepoint = session.begin_nested()
        redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], order)
        savepoint.rollback()
        session.commit()
    assert redeemed() == [] and uses(app, "UNDONE") == 0 and count(app, CouponUse) == 0

    with app.app_context():  # Redeemed in an inner SAVEPOINT that was released, then the
        session = db.session()  # enclosing SAVEPOINT rolled back: still undone.
        order = add_order(session, ids["buyer"], ids["seller"])
        outer = session.begin_nested()
        inner = session.begin_nested()
        redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], order)
        inner.commit()
        outer.rollback()
        session.commit()
    assert redeemed() == [] and uses(app, "UNDONE") == 0

    with app.app_context():  # Redeemed in a released SAVEPOINT: the outer commit logs it.
        session = db.session()
        order = add_order(session, ids["buyer"], ids["seller"])
        savepoint = session.begin_nested()
        redeem_coupon(session, CouponQuote(coupon_id, 100), ids["buyer"], order)
        savepoint.commit()
        assert redeemed() == []
        session.commit()
    assert redeemed() == [[order]] and uses(app, "UNDONE") == 1


# ---------------------------------------------------------------- Finance coupon API


def definition(**overrides):
    body = {
        "code": "SPRING25",
        "type": "percentage",
        "value": 25,
        "valid_from": "2026-11-01T00:00:00Z",
        "valid_until": "2026-12-01T00:00:00+02:00",
        "max_uses": 50,
    }
    body.update(overrides)
    return body


def create(client, body):
    return client.post("/api/finance/coupons", json=body, headers=csrf(client))


def test_finance_creates_a_coupon_and_the_event_is_audited(app, client, ids, audit):
    login(client, "finance")
    response = create(client, definition(code="  spring25 "))
    assert response.status_code == 201, response.json
    coupon = response.json["coupon"]
    assert _conforms(response.json, SCHEMAS["CouponResponse"], SCHEMAS) == []
    assert coupon["code"] == "SPRING25" and coupon["uses_count"] == 0
    assert coupon["valid_from"] == "2026-11-01T00:00:00+00:00"
    assert coupon["valid_until"] == "2026-11-30T22:00:00+00:00"  # Converted to UTC.
    with app.app_context():
        stored = db.session.get(Coupon, coupon["id"])
        assert stored.created_by == ids["finance"]
        assert (stored.type, stored.value, stored.max_uses) == ("percentage", 25, 50)
    [event] = [r for r in audit if r["event"] == "coupon_created"]
    assert event["actor_id"] == ids["finance"] and event["action"] == "coupon.create"
    assert (event["resource_type"], event["resource_id"]) == ("Coupon", coupon["id"])
    decisions = [r for r in audit if r.get("action") == "coupon.create"]
    # The guard's allow, then the handler's final allow on the locked actor row.
    assert [(r["event"], r["decision"]) for r in decisions[:2]] == [("authorization", "allow")] * 2


# Committed after the central guard allowed the request, before the handler's lock.
ACTOR_CHANGES = {
    "version": ({"session_version": User.session_version + 1}, ("account", "session_invalid")),
    "suspension": ({"suspended": True}, ("account", "session_invalid")),
    "role": ({"is_finance": False, "is_admin": True}, ("RBAC", "role_not_permitted")),
    "expiry": (None, ("account", "session_invalid")),
}


def finance_create_denied(app, client, response, audit, finance_id, expected_decision):
    """403, no coupon, no success event, one final denial after the guard's allow."""
    assert response.status_code == 403, response.json
    assert response.json["error"]["code"] == "forbidden"
    assert count(app, Coupon, Coupon.code == "SPRING25") == 0
    assert not [r for r in audit if r["event"] != "authorization"]
    rows = [r for r in audit if r["action"] == "coupon.create"]
    assert [r["decision"] for r in rows] == ["allow", "deny"], rows
    denial = rows[-1]
    assert (denial["policy"], denial["reason"]) == expected_decision
    assert denial["actor_id"] == finance_id
    request_id = response.headers["X-Request-ID"]
    assert denial["request_id"] == response.json["error"]["request_id"] == request_id
    assert "SPRING25" not in json.dumps(audit)


@pytest.mark.parametrize("change", sorted(ACTOR_CHANGES))
def test_coupon_create_rechecks_the_locked_finance_actor(
    app, client, ids, audit, monkeypatch, change
):
    login(client, "finance")
    audit.clear()  # Only this request's records.
    values, expected_decision = ACTOR_CHANGES[change]
    with client.session_transaction() as signed:
        expires = signed["authenticated_at"] + app.config["AUTH_SESSION_MAX_AGE_SECONDS"]
    with app.app_context():
        engine = db.engine
    fired = []

    def after_guard(state):
        statement = state.statement
        if fired or not state.is_select or getattr(statement, "_for_update_arg", None) is None:
            return
        assert statement.column_descriptions[0]["entity"] is User
        fired.append(True)
        if values is None:
            monkeypatch.setattr(auth, "session_now", lambda: expires)
            return
        with Session(engine) as writer:
            writer.execute(update(User).where(User.id == ids["finance"]).values(**values))
            writer.commit()

    event.listen(Session, "do_orm_execute", after_guard)
    try:
        response = create(client, definition())
    finally:
        event.remove(Session, "do_orm_execute", after_guard)
    assert fired, "the handler never locked its actor row"
    finance_create_denied(app, client, response, audit, ids["finance"], expected_decision)


def test_database_failure_after_the_lock_creates_nothing_and_hides_the_error(
    app, client, audit, monkeypatch
):
    login(client, "finance")
    audit.clear()

    def fail_commit(session):
        raise SQLAlchemyError("Secret internal database exception text")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = create(client, definition())
    monkeypatch.undo()
    assert response.status_code == 500, response.json
    assert response.json["error"]["code"] == "internal_error"
    assert "Secret" not in response.text
    assert count(app, Coupon, Coupon.code == "SPRING25") == 0
    assert not [r for r in audit if r["event"] == "coupon_created"]


def test_coupon_create_share_locks_the_actor_before_touching_coupons(app, client):
    login(client, "finance")
    seen = []

    def record(state):
        statement = state.statement
        if not state.is_select:
            return
        lock = getattr(statement, "_for_update_arg", None)
        entity = statement.column_descriptions[0]["entity"]
        seen.append((entity, None if lock is None else ("share" if lock.read else "update")))

    event.listen(Session, "do_orm_execute", record)
    try:
        response = create(client, definition())
    finally:
        event.remove(Session, "do_orm_execute", record)
    assert response.status_code == 201, response.json
    locked = [(entity, mode) for entity, mode in seen if mode is not None]
    assert locked == [(User, "share")], seen  # Same User-first order as checkout.
    first_coupon_read = next(i for i, (entity, _) in enumerate(seen) if entity is Coupon)
    assert seen.index((User, "share")) < first_coupon_read


def test_fixed_coupon_value_is_cents(client):
    login(client, "finance")
    response = create(client, definition(code="TENOFF", type="fixed", value=1000))
    assert response.status_code == 201 and response.json["coupon"]["value"] == 1000


@pytest.mark.parametrize(
    "overrides",
    [
        {"uses_count": 0},  # Server-owned fields are never accepted.
        {"created_by": "11111111-1111-4111-8111-111111111111"},
        {"id": "11111111-1111-4111-8111-111111111111"},
        {"code": "BAD CODE"},
        {"code": ""},
        {"code": 7},
        {"type": "bogus"},
        {"type": "PERCENTAGE"},
        {"value": 0},
        {"value": -5},
        {"value": 101},  # Percentage above 100.
        {"value": 10.5},
        {"value": True},
        {"value": "25"},
        {"type": "fixed", "value": 9_000_000_000_001},
        {"max_uses": 0},
        {"max_uses": -1},
        {"max_uses": 2_147_483_648},
        {"max_uses": True},
        {"max_uses": 1.0},
        {"valid_from": "2026-11-01T00:00:00"},  # Naive time: ambiguous.
        {"valid_from": "2026-11-01"},
        {"valid_from": "01/11/2026"},
        {"valid_from": "2026-13-01T00:00:00Z"},
        {"valid_from": 1_700_000_000},
        {"valid_from": "0001-01-01T00:00:00+01:00"},  # Overflows when converted to UTC.
        {"valid_from": "1999-12-31T23:59:59Z"},  # Outside the supported year range.
        {"valid_until": "9999-12-31T23:59:59.999999Z"},  # Unreadable in non-UTC sessions.
        {"valid_from": "2026-11-01T00:00:00+05:60"},  # Offset minutes out of range.
        {"valid_from": "2026-11-01T00:00:00+24:00"},
        {"valid_from": "2026-11-01t00:00:00z"},
        {"valid_until": "2026-11-01T00:00:00Z"},  # Equal to valid_from.
        {"valid_until": "2026-10-31T23:59:59Z"},  # Before valid_from.
    ],
)
def test_invalid_coupon_definitions_are_rejected(app, client, overrides):
    login(client, "finance")
    before = count(app, Coupon)
    response = create(client, definition(**overrides))
    assert response.status_code == 422, (overrides, response.json)
    assert response.json["error"]["code"] == "validation_error"
    assert count(app, Coupon) == before


@pytest.mark.parametrize(
    "missing", ["code", "type", "value", "valid_from", "valid_until", "max_uses"]
)
def test_every_coupon_field_is_required(app, client, missing):
    login(client, "finance")
    body = definition()
    del body[missing]
    assert create(client, body).status_code == 422


@pytest.mark.parametrize("body", [[], "SPRING25", 25])
def test_coupon_body_must_be_an_object(client, body):
    login(client, "finance")
    assert create(client, body).status_code == 422


@pytest.mark.parametrize("code", ["WELCOME10", "welcome10", " Welcome10 "])
def test_duplicate_code_is_a_conflict(app, client, code):
    login(client, "finance")
    before = count(app, Coupon)
    response = create(client, definition(code=code))
    assert response.status_code == 409 and response.json["error"]["code"] == "conflict"
    assert count(app, Coupon) == before


@pytest.mark.parametrize("account", ["buyer", "seller", "unverified"])
def test_only_finance_can_create_coupons(app, client, account, audit):
    login(client, account)
    assert create(client, definition()).status_code == 403
    assert count(app, Coupon, Coupon.code == "SPRING25") == 0
    denial = [r for r in audit if r.get("action") == "coupon.create"][-1]
    assert (denial["decision"], denial["policy"]) == ("deny", "RBAC")


def test_admin_is_denied_coupon_creation_by_rbac(app, client, ids, audit):
    with app.app_context():
        db.session.get(User, ids["admin"]).must_reset_credentials = False  # After bootstrap.
        db.session.commit()
    login(client, "admin")
    response = create(client, definition())
    assert response.status_code == 403 and response.json["error"]["code"] == "forbidden"
    denial = [r for r in audit if r.get("action") == "coupon.create"][-1]
    assert (denial["policy"], denial["reason"]) == ("RBAC", "role_not_permitted")
    assert count(app, Coupon, Coupon.code == "SPRING25") == 0


def test_coupon_creation_needs_login_and_csrf(app, client):
    assert create(client, definition()).status_code == 401
    login(client, "finance")
    response = client.post("/api/finance/coupons", json=definition())
    assert response.status_code == 400 and response.json["error"]["code"] == "csrf_failed"
    assert count(app, Coupon, Coupon.code == "SPRING25") == 0


def test_parse_coupon_definition_returns_utc_datetimes():
    parsed = parse_coupon_definition(definition(valid_from="2026-11-01T05:30:00.250000+05:30"))
    assert parsed.valid_from == datetime(2026, 11, 1, 0, 0, 0, 250000, tzinfo=UTC)
    assert parsed.valid_from.tzinfo is UTC


# ---------------------------------------------------------------- Finance payment list


def test_finance_lists_payments_with_amounts_and_ids_only(app, client, ids):
    with app.app_context():
        session = db.session()
        for status in ("Approved", "Declined"):
            order = add_order(session, ids["buyer"], ids["seller"], "Paid", 1500)
            session.add(
                Payment(
                    order_id=order, charge_id=str(uuid.uuid4()), status=status, amount_cents=1500
                )
            )
        session.commit()
    login(client, "finance")
    response = client.get("/api/finance/payments")
    assert response.status_code == 200
    assert _conforms(response.json, SCHEMAS["PaymentList"], SCHEMAS) == []
    items = response.json["items"]
    assert [p["id"] for p in items] == sorted(p["id"] for p in items)
    assert sorted(p["status"] for p in items) == ["Approved", "Declined"]
    assert all(set(p) == set(SCHEMAS["Payment"]["properties"]) for p in items)
    text = response.get_data(as_text=True)
    assert "Not for Finance" not in text and "buyer@demo.local" not in text  # T25.
    assert all(datetime.fromisoformat(p["created_at"]).utcoffset() == timedelta(0) for p in items)


def add_payments(app, ids, number):
    with app.app_context():
        session = db.session()
        for _ in range(number):
            order = add_order(session, ids["buyer"], ids["seller"])
            session.add(
                Payment(
                    order_id=order, charge_id=str(uuid.uuid4()), status="Approved", amount_cents=1
                )
            )
        session.commit()
        return sorted(session.scalars(select(Payment.id)))


def read_all_pages(client, query=""):
    """Follow next_after to the end; return every page's IDs in order."""
    pages, after = [], None
    while True:
        separator = "&" if query else ""
        url = "/api/finance/payments?" + query + (f"{separator}after={after}" if after else "")
        response = client.get(url)
        assert response.status_code == 200
        assert _conforms(response.json, SCHEMAS["PaymentList"], SCHEMAS) == []
        pages.append([payment["id"] for payment in response.json["items"]])
        after = response.json["next_after"]
        if after is None:
            return pages
        assert after == pages[-1][-1]
        assert len(pages) < 50, "pagination must end"


def test_finance_reaches_every_payment_page_by_page(app, client, ids):
    """Project brief: the Finance Officer views ALL payments, not only the first 100."""
    every = add_payments(app, ids, 150)
    login(client, "finance")
    pages = read_all_pages(client)
    assert [len(page) for page in pages] == [100, 50]  # Each page is still capped at 100.
    assert [payment for page in pages for payment in page] == every  # All, once, in order.


def test_page_size_and_an_exact_last_page(app, client, ids):
    every = add_payments(app, ids, 14)
    login(client, "finance")
    pages = read_all_pages(client, "limit=7")
    assert [len(page) for page in pages] == [7, 7]  # No empty third page.
    assert [payment for page in pages for payment in page] == every


def test_a_new_payment_between_pages_never_repeats_a_seen_row(app, client, ids):
    add_payments(app, ids, 10)
    login(client, "finance")
    first = client.get("/api/finance/payments?limit=5").json
    add_payments(app, ids, 3)  # Committed while the officer is between pages.
    seen, rest, after = [p["id"] for p in first["items"]], [], first["next_after"]
    while after:
        page = client.get(f"/api/finance/payments?limit=5&after={after}").json
        rest += [p["id"] for p in page["items"]]
        after = page["next_after"]
    assert not set(seen) & set(rest)
    assert seen + rest == sorted(seen + rest)
    with app.app_context():
        later = set(db.session.scalars(select(Payment.id).where(Payment.id > seen[-1])))
    assert set(rest) == later  # Every row after the cursor, including new ones, is reached.


@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=101",
        "limit=-1",
        "limit=1.5",
        "limit=true",
        "limit=abc",
        "limit=",
        "limit=007",
        "limit=%205",
        "after=not-an-id",
        "after=",
        "after=FFFFFFFF-FFFF-4FFF-BFFF-FFFFFFFFFFFF",
        "after=00000000-0000-4000-8000-000000000000%27%20OR%201=1--",
        "limit=5&limit=6",
        "limit=5&after=00000000-0000-4000-8000-000000000000&after=",
    ],
)
def test_invalid_page_requests_are_rejected(app, client, ids, query):
    add_payments(app, ids, 2)
    login(client, "finance")
    response = client.get("/api/finance/payments?" + query)
    assert response.status_code == 422
    assert response.json["error"]["code"] == "validation_error"
    assert "items" not in response.json


def test_other_query_parameters_are_ignored(app, client, ids):
    every = add_payments(app, ids, 3)
    login(client, "finance")
    response = client.get("/api/finance/payments?page=2&offset=100&buyer_id=x")
    assert [p["id"] for p in response.json["items"]] == every


def test_after_is_only_a_position_never_a_lookup(app, client, ids):
    every = add_payments(app, ids, 3)
    login(client, "finance")
    low = client.get("/api/finance/payments?after=00000000-0000-4000-8000-000000000000").json
    assert [p["id"] for p in low["items"]] == every and low["next_after"] is None
    high = client.get("/api/finance/payments?after=ffffffff-ffff-4fff-bfff-ffffffffffff").json
    assert high == {"items": [], "next_after": None}


def test_page_parameters_never_bypass_the_finance_role(client):
    login(client, "buyer")
    valid = "/api/finance/payments?limit=1&after=00000000-0000-4000-8000-000000000000"
    assert client.get(valid).status_code == 403  # The guard decides before any page parsing,
    assert client.get("/api/finance/payments?limit=abc").status_code == 403  # so no 422 leaks.


def test_empty_payment_list(client):
    login(client, "finance")
    assert client.get("/api/finance/payments").json == {"items": [], "next_after": None}


@pytest.mark.parametrize("account", ["buyer", "seller", "unverified"])
def test_only_finance_can_view_payments(client, account):
    login(client, account)
    assert client.get("/api/finance/payments").status_code == 403


def test_admin_cannot_view_payments_and_visitor_must_log_in(app, client, ids):
    assert client.get("/api/finance/payments").status_code == 401
    with app.app_context():
        db.session.get(User, ids["admin"]).must_reset_credentials = False
        db.session.commit()
    login(client, "admin")
    response = client.get("/api/finance/payments")
    assert response.status_code == 403 and response.json["error"]["code"] == "forbidden"


# ---------------------------------------------------------------- Buyer coupon preview


def preview_body(product_id, code, quantity=1):
    return {"items": [{"product_id": product_id, "quantity": quantity}], "coupon_code": code}


def preview(client, payload, **kwargs):
    return client.post("/api/coupons/preview", json=payload, headers=csrf(client), **kwargs)


@pytest.mark.parametrize(
    "code,quantity,expected",
    [
        ("WELCOME10", 3, (6000, 600, 5400)),
        (" welcome10 ", 1, (2000, 200, 1800)),
        ("FIXED500", 1, (2000, 500, 1500)),
        ("FIXED500", 2, (4000, 500, 3500)),
    ],
)
def test_preview_shows_the_discounted_total(client, ids, code, quantity, expected):
    login(client)
    response = preview(client, preview_body(ids["Demo Notebook"], code, quantity))
    assert response.status_code == 200, response.json
    assert _conforms(response.json, SCHEMAS["CouponPreview"], SCHEMAS) == []
    body = response.json
    assert (body["subtotal_cents"], body["discount_cents"], body["total_cents"]) == expected
    assert body["currency"] == "USD"


def test_preview_rounds_half_up_and_caps_fixed_discounts(app, client):
    odd = add_product(app, "seller", "Odd Price", 1005)
    add_coupon(app, "HALF10", value=10)
    add_coupon(app, "HUGE", "fixed", 9_999_999)
    login(client)
    assert preview(client, preview_body(odd, "HALF10")).json["discount_cents"] == 101
    capped = preview(client, preview_body(odd, "HUGE")).json
    assert (capped["discount_cents"], capped["total_cents"]) == (1005, 0)


@pytest.mark.parametrize("code", ["EXPIRED10", "NOSUCHCODE"])
def test_preview_rejects_expired_and_unknown_codes_alike(client, ids, code):
    login(client)
    response = preview(client, preview_body(ids["Demo Notebook"], code))
    assert response.status_code == 422
    assert response.json["error"]["message"] == INVALID_COUPON


def test_preview_does_not_reserve_a_use(app, client, ids):
    login(client)
    for _ in range(5):
        assert preview(client, preview_body(ids["Demo Notebook"], "LASTUSE")).status_code == 200
    assert uses(app, "LASTUSE") == 0 and count(app, CouponUse) == 0
    other = app.test_client()
    login(other, "unverified")
    assert preview(other, preview_body(ids["Demo Notebook"], "LASTUSE")).status_code == 200


def test_preview_matches_checkout_to_the_cent(app, client, ids, gateway):
    odd = add_product(app, "seller", "Odd Price", 1005)
    add_coupon(app, "HALF15", value=15)
    login(client)
    quoted = preview(client, preview_body(odd, "HALF15", 3)).json
    order = client.post(
        "/api/checkout",
        json={
            **preview_body(odd, "HALF15", 3),
            "shipping_address": "Bliss Street, Beirut",
            "test_card_label": "TEST-APPROVE",
            "idempotency_key": f"preview-match-{uuid.uuid4()}",
        },
        headers=csrf(client),
    ).json["order"]
    assert quoted["subtotal_cents"] == order["subtotal_cents"] == 3015
    assert quoted["discount_cents"] == order["discount_cents"] == 452  # 452.25 -> 452.
    assert quoted["total_cents"] == order["total_cents"] == 2563


def test_coupon_already_used_by_this_buyer_is_a_conflict(app, client, ids, gateway, audit):
    """Live attack checklist row 11: the same buyer uses FIXED500 twice."""
    login(client)
    payload = {
        "items": [{"product_id": ids["Demo Notebook"], "quantity": 1}],
        "shipping_address": "Bliss Street, Beirut",
        "test_card_label": "TEST-APPROVE",
        "coupon_code": "FIXED500",
    }
    first = client.post(
        "/api/checkout",
        json={**payload, "idempotency_key": f"a-{uuid.uuid4()}"},
        headers=csrf(client),
    )
    assert first.status_code == 201 and first.json["order"]["discount_cents"] == 500
    second = client.post(
        "/api/checkout",
        json={**payload, "idempotency_key": f"b-{uuid.uuid4()}"},
        headers=csrf(client),
    )
    assert second.status_code == 409
    assert gateway.calls == 1  # Refused in the locked quote, before any second charge.
    response = preview(client, preview_body(ids["Demo Notebook"], "FIXED500"))
    assert response.status_code == 409
    assert uses(app, "FIXED500") == 1
    [event] = [r for r in audit if r["event"] == "coupon_redeemed"]
    assert event["resource_ids"] == [first.json["order"]["id"]]
    assert event["amount_cents"] == 500


def test_declined_checkout_neither_redeems_nor_audits_a_use(app, client, ids, gateway, audit):
    login(client)
    response = client.post(
        "/api/checkout",
        json={
            **preview_body(ids["Demo Notebook"], "LASTUSE"),
            "shipping_address": "Bliss Street, Beirut",
            "test_card_label": "TEST-DECLINE",
            "idempotency_key": f"decline-{uuid.uuid4()}",
        },
        headers=csrf(client),
    )
    assert response.status_code == 201 and response.json["order"]["status"] == "Failed"
    assert uses(app, "LASTUSE") == 0
    assert not [r for r in audit if r["event"] == "coupon_redeemed"]
    assert preview(client, preview_body(ids["Demo Notebook"], "LASTUSE")).status_code == 200


def test_exhausted_coupon_is_a_conflict_in_preview(app, client, ids):
    with app.app_context():
        db.session.scalar(select(Coupon).where(Coupon.code == "LASTUSE")).uses_count = 1
        db.session.commit()
    login(client)
    response = preview(client, preview_body(ids["Demo Notebook"], "LASTUSE"))
    assert response.status_code == 409 and "no remaining uses" in response.json["error"]["message"]


def test_preview_applies_checkout_cart_rules(app, client, ids, demo_hash):
    add_seller(app, demo_hash)
    other = add_product(app, "second", "Other Store Item", 1000)
    login(client)
    mixed = {
        "items": [
            {"product_id": ids["Demo Notebook"], "quantity": 1},
            {"product_id": other, "quantity": 1},
        ],
        "coupon_code": "WELCOME10",
    }
    response = preview(client, mixed)
    assert response.status_code == 422 and "one seller" in response.json["error"]["message"]
    response = preview(client, preview_body(ids["Last Unit"], "WELCOME10", quantity=2))
    assert response.status_code == 409


@pytest.mark.parametrize(
    "payload_change",
    [
        {"subtotal_cents": 1},  # Client money fields are never accepted.
        {"discount_cents": 2000},
        {"buyer_id": "11111111-1111-4111-8111-111111111111"},
    ],
)
def test_preview_rejects_extra_fields(client, ids, payload_change):
    login(client)
    payload = {**preview_body(ids["Demo Notebook"], "WELCOME10"), **payload_change}
    assert preview(client, payload).status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"items": []},
        {"coupon_code": "WELCOME10"},
        {"items": [{"product_id": "x", "quantity": 1}], "coupon_code": "WELCOME10"},
    ],
)
def test_preview_validates_its_body(client, payload):
    login(client)
    assert preview(client, payload).status_code == 422


@pytest.mark.parametrize("quantity", [0, -1, 1.5, True, "1", 1_000_001])
def test_preview_rejects_bad_quantities(client, ids, quantity):
    login(client)
    payload = preview_body(ids["Demo Notebook"], "WELCOME10", quantity=quantity)
    assert preview(client, payload).status_code == 422


@pytest.mark.parametrize(
    "account,product,status",
    [
        ("seller", "Demo Notebook", 403),  # P3: own product, even with the Buyer role.
        ("buyer", "Private Draft", 403),  # P3: Drafts are not purchasable.
        ("finance", "Demo Notebook", 403),  # RBAC: Finance is not a Buyer.
    ],
)
def test_preview_is_governed_by_rbac_and_p3(app, client, ids, account, product, status, audit):
    login(client, account)
    response = preview(client, preview_body(ids[product], "WELCOME10"))
    assert response.status_code == status
    denial = [r for r in audit if r.get("action") == "coupon.preview"][-1]
    assert denial["decision"] == "deny"
    assert denial["policy"] == ("RBAC" if account == "finance" else "P3")


def test_preview_needs_login_and_csrf(client, ids):
    assert preview(client, preview_body(ids["Demo Notebook"], "WELCOME10")).status_code == 401
    login(client)
    response = client.post(
        "/api/coupons/preview", json=preview_body(ids["Demo Notebook"], "WELCOME10")
    )
    assert response.status_code == 400 and response.json["error"]["code"] == "csrf_failed"


@pytest.mark.parametrize("app", [True], indirect=True)
def test_preview_limit_follows_the_buyer_across_ip_addresses(app, client, ids):
    login(client)
    payload = preview_body(ids["Demo Notebook"], "NOSUCHCODE")
    first_ip = [
        preview(client, payload, environ_base={"REMOTE_ADDR": f"10.0.0.{n}"}).status_code
        for n in range(1, 21)
    ]
    assert first_ip == [422] * 20  # Twenty guesses spread over twenty addresses.
    response = preview(client, payload, environ_base={"REMOTE_ADDR": "10.0.0.99"})
    assert response.status_code == 429
    other = app.test_client()  # Another buyer is not affected by this buyer's budget.
    login(other, "unverified")
    response = preview(other, payload, environ_base={"REMOTE_ADDR": "10.0.0.98"})
    assert response.status_code == 422


@pytest.mark.parametrize("app", [True], indirect=True)
def test_preview_limit_also_applies_per_address(app, client, ids):
    payload = preview_body(ids["Demo Notebook"], "NOSUCHCODE")
    login(client)
    other = app.test_client()
    login(other, "unverified")
    statuses = [
        preview(client if n % 2 else other, payload).status_code for n in range(21)
    ]  # Two accounts, one address: ten each is within each account's budget.
    assert statuses[:20] == [422] * 20 and statuses[20] == 429
