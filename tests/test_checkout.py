"""Checkout HTTP integration tests (Abd Rahman) with real inventory/coupon services and a fake gateway.

SQLite proves request handling, money, idempotency, verification and state outcomes.
Row-lock races are proved separately in tests/test_checkout_postgres.py.
"""

import dataclasses
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from sqlalchemy import func, select, update

from marketplace.models import (
    CheckoutAttempt,
    Coupon,
    CouponUse,
    Order,
    OrderItem,
    Payment,
    Product,
    User,
    db,
)
from marketplace.services import checkout as checkout_module
from marketplace.services.checkout import CheckoutPorts, _optional_import, resolve_ports
from marketplace.services.errors import AuthorizationDenied, ValidationError
from shared.payments import request_hash, signed_result
from tests import checkout_fakes
from tests.checkout_fakes import SIGNING_KEY, FakeGateway
from tests.conftest import csrf, login

ADDRESS = "Bliss Street, Hamra, Beirut"


@pytest.fixture
def gateway(app):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    return gateway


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


def body(product_id, quantity=1, **overrides):
    payload = {
        "items": [{"product_id": product_id, "quantity": quantity}],
        "shipping_address": ADDRESS,
        "test_card_label": "TEST-APPROVE",
        "idempotency_key": f"checkout-{uuid.uuid4()}",
    }
    payload.update(overrides)
    return payload


def post(client, payload):
    return client.post("/api/checkout", json=payload, headers=csrf(client))


def count(app, model, *criteria):
    with app.app_context():
        return db.session.scalar(select(func.count()).select_from(model).where(*criteria))


def stock(app, product_id):
    with app.app_context():
        return db.session.get(Product, product_id).stock


def add_coupon(app, code, kind, value, *, max_uses=100, days=(-1, 30)):
    with app.app_context():
        finance = db.session.scalar(select(User).where(User.seed_key == "finance"))
        now = datetime.now(UTC)
        db.session.add(
            Coupon(
                code=code,
                type=kind,
                value=value,
                valid_from=now + timedelta(days=days[0]),
                valid_until=now + timedelta(days=days[1]),
                max_uses=max_uses,
                created_by=finance.id,
            )
        )
        db.session.commit()


# ---------------------------------------------------------------- happy paths


def test_approved_checkout_is_paid_at_server_prices_and_audited(app, client, gateway, ids, audit):
    buyer = login(client)
    response = post(client, body(ids["Demo Notebook"], 2))
    assert response.status_code == 201, response.json
    order = response.json["order"]
    assert response.json["replayed"] is False
    assert order["status"] == "Paid" and order["buyer_id"] == buyer["id"]
    assert order["seller_id"] == ids["seller"]
    assert (order["subtotal_cents"], order["discount_cents"], order["total_cents"]) == (
        4000,
        0,
        4000,
    )
    assert order["items"] == [
        {
            "product_id": ids["Demo Notebook"],
            "name": "Demo Notebook",
            "quantity": 2,
            "unit_price_cents": 2000,
        }
    ]
    assert datetime.fromisoformat(order["created_at"]).utcoffset() == timedelta(0)
    assert stock(app, ids["Demo Notebook"]) == 8
    assert gateway.calls == 1
    with app.app_context():
        payment = db.session.scalar(select(Payment).where(Payment.order_id == order["id"]))
        assert (payment.status, payment.amount_cents, payment.currency) == ("Approved", 4000, "USD")
        attempt = db.session.scalar(select(CheckoutAttempt))
        assert attempt.order_id == order["id"] and attempt.buyer_id == buyer["id"]
    events = {r["event"]: r for r in audit if r["event"] in {"payment", "order_state_change"}}
    assert events["payment"]["payment_status"] == "Approved"
    assert events["payment"]["amount_cents"] == 4000
    assert events["order_state_change"]["to_state"] == "Paid"
    assert events["order_state_change"]["from_state"] is None
    logged = json.dumps(audit)
    assert ADDRESS not in logged and "TEST-APPROVE" not in logged


def _conforms(value, schema, schemas, path="$"):
    """Small OpenAPI 3.0 subset check: $ref, type, nullable, enum, bounds, required,
    additionalProperties=false and arrays. Returns a list of violations."""
    if "$ref" in schema:
        return _conforms(value, schemas[schema["$ref"].rsplit("/", 1)[1]], schemas, path)
    if value is None:
        return [] if schema.get("nullable") else [f"{path}: null not allowed"]
    kinds = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}
    kind = schema.get("type")
    if kind and (not isinstance(value, kinds[kind]) or (kind == "integer" and value is True)):
        return [f"{path}: expected {kind}"]
    errors = []
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in enum")
    if kind == "integer":
        if value < schema.get("minimum", value) or value > schema.get("maximum", value):
            errors.append(f"{path}: out of range")
    if kind == "string" and not schema.get("minLength", 0) <= len(value) <= schema.get(
        "maxLength", len(value)
    ):
        errors.append(f"{path}: bad length")
    if kind == "object":
        properties = schema.get("properties", {})
        errors += [f"{path}.{k}: missing" for k in schema.get("required", []) if k not in value]
        if schema.get("additionalProperties") is False:
            errors += [f"{path}.{k}: unexpected" for k in value if k not in properties]
        for key, item in value.items():
            if key in properties:
                errors += _conforms(item, properties[key], schemas, f"{path}.{key}")
    if kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            errors.append(f"{path}: bad item count")
        for index, item in enumerate(value):
            errors += _conforms(item, schema["items"], schemas, f"{path}[{index}]")
    return errors


@pytest.mark.parametrize("coupon", [None, "WELCOME10"])
def test_response_conforms_to_openapi_checkout_schema(app, client, gateway, ids, coupon):
    login(client)
    extra = {"coupon_code": coupon} if coupon else {}
    response = post(client, body(ids["Demo Notebook"], **extra))
    spec = yaml.safe_load(Path("docs/openapi.yaml").read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]
    assert _conforms(response.json, schemas["CheckoutResponse"], schemas) == []


def test_declined_card_creates_failed_order_and_leaves_stock_and_coupon(
    app, client, gateway, ids, audit
):
    login(client)
    response = post(
        client,
        body(ids["Demo Notebook"], 3, test_card_label="TEST-DECLINE", coupon_code="welcome10"),
    )
    assert response.status_code == 201
    order = response.json["order"]
    assert order["status"] == "Failed"
    assert (order["subtotal_cents"], order["discount_cents"], order["total_cents"]) == (
        6000,
        600,
        5400,
    )
    assert stock(app, ids["Demo Notebook"]) == 10
    with app.app_context():
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == "WELCOME10"))
        assert coupon.uses_count == 0
        assert db.session.scalar(select(func.count()).select_from(CouponUse)) == 0
        payment = db.session.scalar(select(Payment).where(Payment.order_id == order["id"]))
        assert payment.status == "Declined"
    assert any(r.get("to_state") == "Failed" for r in audit)
    assert any(r.get("payment_status") == "Declined" for r in audit)


def test_percentage_coupon_rounds_half_up_and_is_redeemed_once(app, client, gateway, ids):
    add_coupon(app, "HALFUP10", "percentage", 10)
    with app.app_context():
        db.session.execute(
            update(Product).where(Product.id == ids["Demo Notebook"]).values(price_cents=2005)
        )
        db.session.commit()
    login(client)
    response = post(client, body(ids["Demo Notebook"], coupon_code="  halfup10 "))
    assert response.status_code == 201
    order = response.json["order"]
    # 10% of 2005 = 200.5 cents -> 201 (ROUND_HALF_UP), total 1804.
    assert (order["discount_cents"], order["total_cents"]) == (201, 1804)
    with app.app_context():
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == "HALFUP10"))
        assert coupon.uses_count == 1 and order["coupon_id"] == coupon.id
    calls = gateway.calls
    again = post(client, body(ids["Demo Notebook"], coupon_code="HALFUP10"))
    assert again.status_code == 409  # Once per buyer, rejected BEFORE any charge.
    assert gateway.calls == calls


def test_fixed_coupon_never_makes_total_negative(app, client, gateway, ids):
    add_coupon(app, "HUGEFIXED", "fixed", 9_999_999)
    login(client)
    order = post(client, body(ids["Demo Notebook"], coupon_code="HUGEFIXED")).json["order"]
    assert (order["subtotal_cents"], order["discount_cents"], order["total_cents"]) == (
        2000,
        2000,
        0,
    )
    assert order["status"] == "Paid"


@pytest.mark.parametrize("code,status", [("EXPIRED10", 422), ("NOSUCHCODE", 422)])
def test_invalid_coupon_is_rejected_before_charging(client, gateway, ids, code, status):
    login(client)
    assert post(client, body(ids["Demo Notebook"], coupon_code=code)).status_code == status
    assert gateway.calls == 0


def test_last_coupon_use_cannot_be_redeemed_twice(app, client, gateway, ids):
    login(client)
    assert post(client, body(ids["Demo Notebook"], coupon_code="LASTUSE")).status_code == 201
    other = app.test_client()  # A different buyer in a separate browser session.
    login(other, "unverified")
    assert post(other, body(ids["Demo Notebook"], coupon_code="LASTUSE")).status_code == 409
    with app.app_context():
        assert db.session.scalar(select(Coupon).where(Coupon.code == "LASTUSE")).uses_count == 1


# ---------------------------------------------------------------- idempotency


def test_same_key_and_payload_replays_without_second_charge(app, client, gateway, ids):
    login(client)
    payload = body(ids["Demo Notebook"], 2)
    first = post(client, payload)
    second = post(client, payload)
    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json["replayed"] is True
    assert second.json["order"]["id"] == first.json["order"]["id"]
    assert gateway.calls == 1
    assert stock(app, ids["Demo Notebook"]) == 8
    assert count(app, Order) == 1


def test_last_unit_replay_still_works_after_product_disappears_from_checkout_page(
    app, client, gateway, ids
):
    login(client)
    payload = body(ids["Last Unit"])
    first = post(client, payload)
    assert first.status_code == 201
    assert stock(app, ids["Last Unit"]) == 0

    page = client.get("/checkout")
    assert page.status_code == 200
    assert f'data-product="{ids["Last Unit"]}"' not in page.text
    assert 'id="retry-payment" type="button"' in page.text
    replay = post(client, payload)
    assert replay.status_code == 200 and replay.json["replayed"]
    assert replay.json["order"]["id"] == first.json["order"]["id"]
    assert gateway.calls == 1 and count(app, Order) == 1
    assert stock(app, ids["Last Unit"]) == 0


@pytest.mark.parametrize("exception,status", [(ValidationError, 422), (AuthorizationDenied, 403)])
def test_checkout_errors_report_if_gateway_was_already_called(
    app, client, gateway, ids, exception, status
):
    login(client)

    def fail(*args, **kwargs):
        raise exception("Operation rejected.")

    app.extensions["checkout_ports"] = dataclasses.replace(
        checkout_fakes.ports(gateway), load_checkout_products=fail
    )
    before = post(client, body(ids["Demo Notebook"]))
    assert before.status_code == status
    assert before.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0
    app.extensions["checkout_ports"] = dataclasses.replace(
        checkout_fakes.ports(gateway), decrement_stock=fail
    )
    after = post(client, body(ids["Demo Notebook"]))
    assert after.status_code == status
    assert after.json["error"]["details"]["payment_attempted"] is True
    assert gateway.calls == 1
    assert count(app, Order) == 0
    assert stock(app, ids["Demo Notebook"]) == 10


def test_invalid_checkout_shape_is_explicitly_before_payment(client, gateway, ids):
    login(client)
    response = post(client, body(ids["Demo Notebook"], unexpected=True))
    assert response.status_code == 422
    assert response.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0


def test_declined_order_is_also_replayed_not_recharged(client, gateway, ids):
    login(client)
    payload = body(ids["Demo Notebook"], test_card_label="TEST-DECLINE")
    assert post(client, payload).status_code == 201
    replay = post(client, payload)
    assert replay.status_code == 200 and replay.json["order"]["status"] == "Failed"
    assert gateway.calls == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("quantity", 2),
        ("shipping_address", "Another address"),
        ("test_card_label", "TEST-DECLINE"),
        ("coupon_code", "WELCOME10"),
    ],
)
def test_same_key_with_different_payload_is_a_conflict(app, client, gateway, ids, field, value):
    login(client)
    payload = body(ids["Demo Notebook"])
    assert post(client, payload).status_code == 201
    if field == "quantity":
        changed = {**payload, "items": [{"product_id": ids["Demo Notebook"], "quantity": value}]}
    else:
        changed = {**payload, field: value}
    response = post(client, changed)
    assert response.status_code == 409
    assert count(app, Order) == 1 and gateway.calls == 1


def test_idempotency_key_is_scoped_to_the_buyer(app, client, gateway, ids):
    payload = body(ids["Demo Notebook"])
    login(client)
    first = post(client, payload)
    other = app.test_client()  # Login is Visitor-only, so use a separate session.
    login(other, "unverified")
    second = post(other, payload)
    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json["order"]["id"] != second.json["order"]["id"]
    assert len(gateway.charges) == 2  # Different buyer-scoped gateway keys.


# ---------------------------------------------------------------- input and business rules


@pytest.mark.parametrize(
    "extra",
    [
        {"total_cents": 1},
        {"price_cents": 1},
        {"discount_cents": 2000},
        {"status": "Paid"},
        {"payment_status": "Approved"},
        {"buyer_id": "11111111-1111-4111-8111-111111111111"},
        {"seller_id": "11111111-1111-4111-8111-111111111111"},
        {"charge_id": "11111111-1111-4111-8111-111111111111"},
    ],
)
def test_client_money_status_and_identity_fields_are_rejected(app, client, gateway, ids, extra):
    login(client)
    assert post(client, body(ids["Demo Notebook"], **extra)).status_code == 422
    assert count(app, Order) == 0 and gateway.calls == 0


def test_item_level_price_is_rejected(app, client, gateway, ids):
    login(client)
    payload = body(ids["Demo Notebook"])
    payload["items"][0]["unit_price_cents"] = 1
    assert post(client, payload).status_code == 422
    assert gateway.calls == 0


@pytest.mark.parametrize("quantity", [0, -1, 1.5, "1", True, None, 1_000_001])
def test_quantities_must_be_strict_positive_integers(app, client, gateway, ids, quantity):
    login(client)
    assert post(client, body(ids["Demo Notebook"], quantity)).status_code == 422
    assert gateway.calls == 0 and stock(app, ids["Demo Notebook"]) == 10


@pytest.mark.parametrize(
    "field,value",
    [
        ("shipping_address", ""),
        ("shipping_address", "   "),
        ("shipping_address", "x" * 1001),
        ("shipping_address", "Street\x00Name"),
        ("shipping_address", 12),
        ("idempotency_key", "too-short"),
        ("idempotency_key", "has spaces in the key!"),
        ("idempotency_key", "k" * 129),
        ("idempotency_key", "é" * 20),
        ("test_card_label", "test-approve"),
        ("test_card_label", "TEST-APPROVE "),
        ("test_card_label", "4111111111111111"),
        ("coupon_code", ""),
        ("coupon_code", "BAD CODE"),
        ("coupon_code", "ÄÖÜ"),
        ("coupon_code", None),
        ("coupon_code", 5),
    ],
)
def test_invalid_checkout_fields_are_rejected(client, gateway, ids, field, value):
    login(client)
    assert post(client, body(ids["Demo Notebook"], **{field: value})).status_code == 422
    assert gateway.calls == 0


@pytest.mark.parametrize("missing", ["shipping_address", "test_card_label", "idempotency_key"])
def test_required_fields_are_enforced(client, gateway, ids, missing):
    login(client)
    payload = body(ids["Demo Notebook"])
    del payload[missing]
    assert post(client, payload).status_code == 422


def test_quantity_above_stock_is_a_conflict_without_charge(app, client, gateway, ids):
    login(client)
    assert post(client, body(ids["Last Unit"], 2)).status_code == 409
    assert gateway.calls == 0 and stock(app, ids["Last Unit"]) == 1


def _permissive_loader(session, items, *, lock):
    """Loads and locks rows but skips every business check, so the coordinator's own
    checks are the only line of defence in the tests that use it."""
    query = (
        select(Product)
        .where(Product.id.in_([item["product_id"] for item in items]))
        .order_by(Product.id)
        .execution_options(populate_existing=True)
    )
    return list(session.scalars(query.with_for_update() if lock else query))


def test_coordinator_rechecks_stock_itself(app, client, gateway, ids):
    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, load_checkout_products=_permissive_loader
    )
    login(client)
    response = post(client, body(ids["Last Unit"], 2))
    assert response.status_code == 409
    assert gateway.calls == 0 and stock(app, ids["Last Unit"]) == 1


def test_buyer_suspended_after_the_gate_is_stopped_inside_the_transaction(
    app, client, gateway, ids, monkeypatch
):
    """Suspension committed between the route gate and the buyer row lock."""
    original = checkout_module._reserve

    def reserve_then_suspend(session, buyer_id, *args):
        result = original(session, buyer_id, *args)
        session.execute(
            update(User)
            .where(User.id == buyer_id)
            .values(suspended=True)
            .execution_options(synchronize_session=False)
        )
        return result

    monkeypatch.setattr(checkout_module, "_reserve", reserve_then_suspend)
    login(client)
    assert post(client, body(ids["Demo Notebook"])).status_code == 403
    assert gateway.calls == 0 and count(app, Order) == 0


def test_products_from_two_sellers_are_rejected(app, client, gateway, ids):
    with app.app_context():
        other = Product(
            seller_id=ids["unverified"],
            name="Other Seller Item",
            description="Second seller",
            price_cents=100,
            stock=5,
            status="Published",
        )
        db.session.add(other)
        db.session.commit()
        other_id = other.id
    login(client)
    payload = body(ids["Demo Notebook"])
    payload["items"].append({"product_id": other_id, "quantity": 1})
    assert post(client, payload).status_code == 422
    assert gateway.calls == 0 and count(app, Order) == 0


def test_multi_item_order_from_one_seller_totals_every_line(app, client, gateway, ids):
    login(client)
    payload = body(ids["Demo Notebook"], 2)
    payload["items"].append({"product_id": ids["Last Unit"], "quantity": 1})
    order = post(client, payload).json["order"]
    assert order["subtotal_cents"] == 2 * 2000 + 3500
    assert [item["product_id"] for item in order["items"]] == sorted(
        [ids["Demo Notebook"], ids["Last Unit"]]
    )
    assert stock(app, ids["Last Unit"]) == 0


@pytest.mark.parametrize(
    "account,product", [("buyer", "Private Draft"), ("seller", "Demo Notebook")]
)
def test_draft_and_self_purchase_are_denied_by_policy(app, client, gateway, ids, account, product):
    login(client, account)
    assert post(client, body(ids[product])).status_code == 403
    assert count(app, Order) == 0 and gateway.calls == 0


def test_policy_is_rechecked_on_locked_rows(app, client, gateway, ids, audit):
    """A product unpublished after the route gate but before the lock must not be sold."""

    def unpublished_while_waiting(session, items, *, lock):
        session.execute(
            update(Product)
            .where(Product.id == items[0]["product_id"])
            .values(status="Draft")
            .execution_options(synchronize_session=False)
        )
        return list(
            session.scalars(
                select(Product)
                .where(Product.id.in_([i["product_id"] for i in items]))
                .execution_options(populate_existing=True)
            )
        )

    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, load_checkout_products=unpublished_while_waiting
    )
    login(client)
    assert post(client, body(ids["Demo Notebook"])).status_code == 403
    assert gateway.calls == 0 and count(app, Order) == 0
    p3 = [r for r in audit if r.get("action") == "checkout.create" and r.get("policy") == "P3"]
    assert [r["decision"] for r in p3] == ["allow", "deny"]  # Route gate, then locked recheck.
    with app.app_context():  # The whole transaction rolled back.
        assert db.session.get(Product, ids["Demo Notebook"]).status == "Published"


# ---------------------------------------------------------------- payment verification


def _tamper_amount(envelope):
    envelope["payment"]["amount_cents"] = 1
    return envelope


def _forge_signature(envelope):
    envelope["payment"]["amount_cents"] = 1
    return signed_result(envelope["payment"], "attacker-controlled-key-" * 3)


@pytest.mark.parametrize("tamper", [_tamper_amount, _forge_signature])
def test_unverifiable_gateway_result_never_creates_an_order(app, client, ids, tamper, audit):
    gateway = FakeGateway(tamper=tamper)
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    payload = body(ids["Demo Notebook"])
    response = post(client, payload)
    assert response.status_code == 502
    assert response.json["error"]["code"] == "payment_verification_failed"
    assert count(app, Order) == 0 and count(app, Payment) == 0
    # The key stays durably bound to this exact request (T40): it was committed before
    # the charge, so the order rollback cannot erase it. Only the same request may resume.
    assert count(app, CheckoutAttempt) == 1
    assert stock(app, ids["Demo Notebook"]) == 10
    rejected = [r for r in audit if r["event"] == "payment_rejected"]
    assert len(rejected) == 1 and rejected[0]["reason"] == "verification_failed"
    assert rejected[0]["amount_cents"] == 2000 and ADDRESS not in json.dumps(audit)
    # Retry with the SAME key after the channel is fixed: gateway returns the SAME charge.
    gateway.tamper = None
    retry = post(client, payload)
    assert retry.status_code == 201 and retry.json["order"]["status"] == "Paid"
    assert len(gateway.charges) == 1


def test_same_key_retry_after_price_change_is_refused_without_new_charge(app, client, ids, audit):
    """Contract step 6: a key is never reused for a recomputed different amount."""
    gateway = FakeGateway(tamper=_tamper_amount)
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    payload = body(ids["Demo Notebook"])
    assert post(client, payload).status_code == 502  # Charge stored at 2000, no order.
    with app.app_context():
        db.session.get(Product, ids["Demo Notebook"]).price_cents = 2500
        db.session.commit()
    gateway.tamper = None
    retry = post(client, payload)
    assert retry.status_code == 409
    assert "different details" in retry.json["error"]["message"]
    # The earlier charge may exist without an order (T40): never advise a blind restart.
    assert "Check My orders" in retry.json["error"]["message"]
    assert retry.json["error"]["details"]["payment_attempted"] is True
    assert "checkout_retired" not in retry.json["error"]["details"]
    assert len(gateway.charges) == 1  # The gateway refused; no second charge exists.
    stored = next(iter(gateway.charges.values()))
    assert stored["amount_cents"] == 2000
    assert count(app, Order) == 0
    assert [r["reason"] for r in audit if r["event"] == "payment_rejected"] == [
        "verification_failed",
        "gateway_key_conflict",
    ]


@dataclasses.dataclass
class _TypedPayment:
    protocol_version: int
    charge_id: str
    status: str
    amount_cents: int
    currency: str
    idempotency_key: str
    request_hash: str


def test_typed_payment_results_are_accepted(app, client, ids):
    """VerifiedPayment is a TypedDict (dict); a dataclass result must also work."""
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(
        charge_gateway=lambda payload: _TypedPayment(**gateway.charge_gateway(payload))
    )
    login(client)
    response = post(client, body(ids["Demo Notebook"]))
    assert response.status_code == 201 and response.json["order"]["status"] == "Paid"


def _unsigned_result(**changes):
    def charge(payload):
        result = {
            "protocol_version": 1,
            "charge_id": str(uuid.uuid4()),
            "status": "Approved",
            "amount_cents": payload["amount_cents"],
            "currency": payload["currency"],
            "idempotency_key": payload["idempotency_key"],
            "request_hash": request_hash(payload),
        }
        result.update(changes)
        return result

    return charge


@pytest.mark.parametrize(
    "changes",
    [
        {"amount_cents": 1},
        {"amount_cents": True},
        {"currency": "EUR"},
        {"status": "Paid"},
        {"idempotency_key": "another-gateway-key-0001"},
        {"request_hash": "0" * 64},
        {"protocol_version": 2},
        {"charge_id": "not-a-uuid"},
        {"extra": "field"},
    ],
)
def test_coordinator_rechecks_payment_bindings(app, client, ids, changes):
    """Even if a gateway client forgot a check, the server total must match exactly."""
    app.extensions["checkout_ports"] = checkout_fakes.ports(
        charge_gateway=_unsigned_result(**changes)
    )
    login(client)
    assert post(client, body(ids["Demo Notebook"])).status_code == 502
    assert count(app, Order) == 0 and stock(app, ids["Demo Notebook"]) == 10


def test_a_charge_id_can_be_bound_to_only_one_order(app, client, ids):
    gateway = FakeGateway(fixed_charge_id=str(uuid.uuid4()))
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    login(client)
    assert post(client, body(ids["Demo Notebook"])).status_code == 201
    assert post(client, body(ids["Demo Notebook"])).status_code == 502
    assert count(app, Order) == 1 and stock(app, ids["Demo Notebook"]) == 9


def test_gateway_idempotency_conflict_is_reported_without_order(app, client, ids):
    def conflict(payload):
        from marketplace.services.errors import ConflictError

        raise ConflictError("Gateway idempotency key reused with another request.")

    app.extensions["checkout_ports"] = checkout_fakes.ports(charge_gateway=conflict)
    login(client)
    assert post(client, body(ids["Demo Notebook"])).status_code == 409
    assert count(app, Order) == 0


def test_gateway_signature_key_is_never_exposed(client, gateway, ids):
    login(client)
    response = post(client, body(ids["Demo Notebook"]))
    assert SIGNING_KEY not in response.text and "signature" not in response.text


# ---------------------------------------------------------------- integration boundaries


def test_unmerged_teammate_services_return_honest_501(app, client, ids):
    app.extensions["checkout_ports"] = CheckoutPorts()
    login(client)
    response = post(client, body(ids["Demo Notebook"]))
    assert response.status_code == 501 and response.json["error"]["code"] == "not_implemented"
    assert count(app, CheckoutAttempt) == 0


def test_default_ports_resolve_real_inventory_and_verified_gateway(app):
    from marketplace.services.gateway_client import charge_gateway
    from marketplace.services.inventory import decrement_stock, load_checkout_products

    resolved = resolve_ports(app)
    assert resolved.load_checkout_products is load_checkout_products
    assert resolved.decrement_stock is decrement_stock
    assert resolved.charge_gateway is charge_gateway


def test_failure_after_real_inventory_decrement_rolls_back_checkout(
    app, client, gateway, ids, audit
):
    from marketplace.services.inventory import decrement_stock

    def decrement_then_fail(session, products, items):
        decrement_stock(session, products, items)
        raise RuntimeError("Failure after stock update")

    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, decrement_stock=decrement_then_fail
    )
    login(client)
    with pytest.raises(RuntimeError, match="Failure after stock update"):
        post(client, body(ids["Demo Notebook"], 2))
    assert stock(app, ids["Demo Notebook"]) == 10
    for model in (Order, OrderItem, Payment):
        assert count(app, model) == 0
    assert not [r for r in audit if r["event"] in {"payment", "order_state_change"}]
    assert len(gateway.charges) == 1  # T40: a marketplace rollback cannot undo a charge.
    with app.app_context():  # ...but the request binding survives it, unresolved.
        attempt = db.session.scalar(select(CheckoutAttempt))
        assert attempt is not None and attempt.order_id is None


def test_no_coupon_checkout_needs_no_coupon_service(app, client, ids):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, quote_coupon=None, redeem_coupon=None
    )
    login(client)
    assert post(client, body(ids["Demo Notebook"])).status_code == 201
    assert post(client, body(ids["Demo Notebook"], coupon_code="WELCOME10")).status_code == 501


def test_optional_import_distinguishes_missing_module_from_broken_module():
    assert _optional_import("marketplace.services.not_merged_yet", "anything") is None
    assert _optional_import("marketplace.services.pricing", "missing_function") is None
    assert callable(_optional_import("marketplace.services.pricing", "apply_discount"))


def test_helper_that_commits_is_detected_and_no_order_is_created(app, client, gateway, ids):
    def committing_loader(session, items, *, lock):
        products = checkout_fakes.load_checkout_products(session, items, lock=lock)
        session.commit()  # Contract violation: helpers must never commit.
        return products

    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, load_checkout_products=committing_loader
    )
    login(client)
    payload = body(ids["Demo Notebook"])
    with pytest.raises(RuntimeError, match="must not commit"):
        post(client, payload)
    assert count(app, Order) == 0 and gateway.calls == 0
    # The commit was refused, not just detected: no order exists. The binding row was
    # committed before the helper ran and is kept (review M1); the retry resumes it.
    with app.app_context():
        assert db.session.scalar(select(CheckoutAttempt)).order_id is None
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    assert post(client, payload).status_code == 201  # Same key still works afterwards.


def test_helper_that_swallows_the_refusal_still_aborts_checkout(app, client, gateway, ids):
    def sneaky_loader(session, items, *, lock):
        products = checkout_fakes.load_checkout_products(session, items, lock=lock)
        try:
            session.commit()
        except RuntimeError:
            pass
        return products

    app.extensions["checkout_ports"] = checkout_fakes.ports(
        gateway, load_checkout_products=sneaky_loader
    )
    login(client)
    with pytest.raises(RuntimeError, match="tried to end"):
        post(client, body(ids["Demo Notebook"]))
    assert count(app, Order) == 0 and count(app, CheckoutAttempt) == 1


def test_injected_ports_are_ignored_outside_testing(app):
    injected = CheckoutPorts()
    app.extensions["checkout_ports"] = injected
    app.testing = False
    try:
        assert resolve_ports(app) is not injected
    finally:
        app.testing = True


def test_checkout_requires_csrf_login_and_buyer_role(app, client, gateway, ids):
    payload = body(ids["Demo Notebook"])
    assert client.post("/api/checkout", json=payload).status_code in {400, 401}
    assert post(client, payload).status_code == 401
    login(client)
    assert client.post("/api/checkout", json=payload).status_code == 400  # No CSRF token.
    finance = app.test_client()
    login(finance, "finance")
    assert post(finance, payload).status_code == 403
    assert gateway.calls == 0


def test_suspended_buyer_cannot_check_out(app, client, gateway, ids):
    login(client)
    with app.app_context():
        user = db.session.get(User, ids["buyer"])
        user.suspended = True
        user.session_version += 1
        db.session.commit()
    assert post(client, body(ids["Demo Notebook"])).status_code == 401
    assert gateway.calls == 0


def test_order_items_snapshot_name_and_price(app, client, gateway, ids):
    login(client)
    order_id = post(client, body(ids["Demo Notebook"])).json["order"]["id"]
    with app.app_context():
        product = db.session.get(Product, ids["Demo Notebook"])
        product.name, product.price_cents = "Renamed", 1
        db.session.commit()
        item = db.session.scalar(select(OrderItem).where(OrderItem.order_id == order_id))
        assert (item.name, item.unit_price_cents) == ("Demo Notebook", 2000)
