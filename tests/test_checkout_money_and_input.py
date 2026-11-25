"""Pure unit tests for checkout money arithmetic and request parsing (Abd Rahman)."""

import hashlib
import uuid

import pytest

from marketplace.services.checkout_input import (
    gateway_idempotency_key,
    normalize_coupon_code,
    parse_checkout_request,
    request_fingerprint,
)
from marketplace.services.errors import ValidationError
from marketplace.services.pricing import (
    MAX_CENTS,
    apply_discount,
    fixed_discount_cents,
    line_total_cents,
    percentage_discount_cents,
    subtotal_cents,
)

A = "00000000-0000-4000-8000-00000000000a"
B = "00000000-0000-4000-8000-00000000000b"


@pytest.mark.parametrize(
    "subtotal,percent,expected",
    [
        (2005, 10, 201),  # 200.5 -> 201: half rounds UP, not to even.
        (2015, 10, 202),  # 201.5 -> 202.
        (2004, 10, 200),  # 200.4 -> 200.
        (1, 50, 1),  # 0.5 -> 1.
        (3, 33, 1),  # 0.99 -> 1.
        (999, 100, 999),
        (0, 25, 0),
        (MAX_CENTS, 100, MAX_CENTS),
    ],
)
def test_percentage_discount_rounds_half_up_to_the_cent(subtotal, percent, expected):
    assert percentage_discount_cents(subtotal, percent) == expected


@pytest.mark.parametrize("percent", [0, 101, -5, 10.0, True, "10"])
def test_percentage_must_be_whole_1_to_100(percent):
    with pytest.raises(ValidationError):
        percentage_discount_cents(1000, percent)


def test_fixed_discount_and_apply_discount_are_capped_at_subtotal():
    assert fixed_discount_cents(300, 500) == 300
    assert fixed_discount_cents(3000, 500) == 500
    assert apply_discount(300, 500) == (300, 0)
    assert apply_discount(3000, 500) == (500, 2500)
    assert apply_discount(3000, 0) == (0, 3000)


@pytest.mark.parametrize("bad", [-1, 1.0, True, "100", MAX_CENTS + 1, None])
def test_money_rejects_floats_bools_negatives_and_overflow(bad):
    with pytest.raises(ValidationError):
        apply_discount(1000, bad)
    with pytest.raises(ValidationError):
        line_total_cents(bad, 1)


def test_subtotal_is_exact_integer_arithmetic_and_bounded():
    assert subtotal_cents([(1999, 3), (1, 1)]) == 5998
    assert isinstance(subtotal_cents([(10, 10)]), int)
    with pytest.raises(ValidationError):
        subtotal_cents([(MAX_CENTS, 1), (1, 1)])
    with pytest.raises(ValidationError):
        line_total_cents(100, 0)


def valid(**changes):
    payload = {
        "items": [{"product_id": B, "quantity": 1}, {"product_id": A, "quantity": 2}],
        "shipping_address": "  Bliss Street\r\nBeirut  ",
        "test_card_label": "TEST-APPROVE",
        "idempotency_key": "key_0123456789-abc",
    }
    payload.update(changes)
    return payload


def test_parse_normalizes_sorts_and_trims():
    request = parse_checkout_request(valid(coupon_code=" welcome10 "))
    assert request.items == ((A, 2), (B, 1))
    assert request.item_dicts() == [
        {"product_id": A, "quantity": 2},
        {"product_id": B, "quantity": 1},
    ]
    assert request.shipping_address == "Bliss Street\nBeirut"
    assert request.coupon_code == "WELCOME10"
    assert parse_checkout_request(valid()).coupon_code is None


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        "x",
        valid(items=[]),
        valid(items=[{"product_id": A, "quantity": 1}] * 2),
        valid(items=[{"product_id": A.upper(), "quantity": 1}]),
        valid(items=[{"product_id": "1", "quantity": 1}]),
        valid(items=[{"product_id": A, "quantity": 1, "price_cents": 1}]),
        valid(items=[{"product_id": A, "quantity": 1}] + [{}] * 100),
        valid(total_cents=0),
        {k: v for k, v in valid().items() if k != "idempotency_key"},
    ],
)
def test_parse_rejects_bad_shapes(payload):
    with pytest.raises(ValidationError):
        parse_checkout_request(payload)


def test_fingerprint_binds_every_input_but_ignores_item_order():
    base = parse_checkout_request(valid())
    reordered = parse_checkout_request(valid(items=list(reversed(valid()["items"]))))
    assert request_fingerprint(base) == request_fingerprint(reordered)
    for change in (
        {"shipping_address": "Elsewhere"},
        {"test_card_label": "TEST-DECLINE"},
        {"coupon_code": "FIXED500"},
        {"items": [{"product_id": A, "quantity": 3}, {"product_id": B, "quantity": 1}]},
    ):
        assert request_fingerprint(parse_checkout_request(valid(**change))) != request_fingerprint(
            base
        )


def test_gateway_key_follows_contract_derivation_and_is_buyer_scoped():
    buyer, fingerprint = str(uuid.uuid4()), "a" * 64
    key = gateway_idempotency_key(buyer, "key_0123456789-abc", fingerprint)
    expected = f"{buyer}:key_0123456789-abc:{fingerprint}"
    assert key == hashlib.sha256(expected.encode()).hexdigest()
    assert key != gateway_idempotency_key(str(uuid.uuid4()), "key_0123456789-abc", fingerprint)
    assert len(key) == 64


def test_gateway_key_is_bound_to_the_exact_checkout_request():
    """T12/T40: a modified checkout can never reach the original request's stored charge."""
    buyer = str(uuid.uuid4())
    original = request_fingerprint(parse_checkout_request(valid()))
    for change in (
        {"shipping_address": "Elsewhere"},
        {"test_card_label": "TEST-DECLINE"},
        {"coupon_code": "FIXED500"},
        {"items": [{"product_id": A, "quantity": 1}, {"product_id": B, "quantity": 2}]},
    ):
        modified = request_fingerprint(parse_checkout_request(valid(**change)))
        assert gateway_idempotency_key(buyer, "key_0123456789-abc", modified) != (
            gateway_idempotency_key(buyer, "key_0123456789-abc", original)
        )
    assert gateway_idempotency_key(buyer, "key_0123456789-abc", original) == (
        gateway_idempotency_key(buyer, "key_0123456789-abc", original)
    )


@pytest.mark.parametrize("code", ["", " ", "A" * 41, "SPACE IN", "éTÉ", "DROP;--", 7])
def test_coupon_code_normalization_rejects_unsafe_values(code):
    with pytest.raises(ValidationError):
        normalize_coupon_code(code)
