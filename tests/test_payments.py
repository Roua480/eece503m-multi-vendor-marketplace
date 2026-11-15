import uuid
from copy import deepcopy

import pytest

from shared.payments import (
    PaymentVerificationError,
    request_hash,
    signed_result,
    validate_charge_request,
    verify_result,
)

KEY = "response-signing-test-key-" * 3


@pytest.fixture
def charge_request():
    return {
        "test_card_label": "TEST-APPROVE",
        "amount_cents": 3500,
        "currency": "USD",
        "idempotency_key": "buyer-scoped-gateway-key",
    }


def payment(payload):
    return {
        "protocol_version": 1,
        "charge_id": str(uuid.uuid4()),
        "status": "Approved",
        "amount_cents": payload["amount_cents"],
        "currency": payload["currency"],
        "idempotency_key": payload["idempotency_key"],
        "request_hash": request_hash(payload),
    }


def test_signed_approval_and_decline_verify(charge_request):
    result = payment(charge_request)
    assert verify_result(signed_result(result, KEY), charge_request, KEY) == result
    result["status"] = "Declined"
    assert verify_result(signed_result(result, KEY), charge_request, KEY)["status"] == "Declined"


def test_tampering_and_wrong_key_fail(charge_request):
    envelope = signed_result(payment(charge_request), KEY)
    envelope["payment"]["amount_cents"] = 1
    with pytest.raises(PaymentVerificationError):
        verify_result(envelope, charge_request, KEY)
    with pytest.raises(PaymentVerificationError):
        verify_result(signed_result(payment(charge_request), KEY), charge_request, "other-key-" * 8)


@pytest.mark.parametrize(
    "field,value",
    [
        ("amount_cents", 1),
        ("amount_cents", True),
        ("currency", "EUR"),
        ("idempotency_key", "another-request-key"),
        ("request_hash", "0" * 64),
        ("status", "Paid"),
        ("status", []),
        ("protocol_version", 2),
        ("protocol_version", True),
        ("charge_id", "bad-id"),
    ],
)
def test_signed_but_wrong_bindings_still_fail(charge_request, field, value):
    result = payment(charge_request)
    result[field] = value
    with pytest.raises(PaymentVerificationError):
        verify_result(signed_result(result, KEY), charge_request, KEY)


@pytest.mark.parametrize(
    "envelope",
    [
        None,
        [],
        {},
        {"payment": {}, "signature": None},
        {"payment": {}, "signature": "x", "extra": True},
    ],
)
def test_malformed_responses_fail(charge_request, envelope):
    with pytest.raises(PaymentVerificationError):
        verify_result(envelope, charge_request, KEY)


@pytest.mark.parametrize(
    "field,value",
    [
        ("amount_cents", -1),
        ("amount_cents", True),
        ("amount_cents", 1.5),
        ("currency", "EUR"),
        ("test_card_label", "approve"),
        ("idempotency_key", "short"),
    ],
)
def test_invalid_charge_inputs_rejected(charge_request, field, value):
    charge_request[field] = value
    with pytest.raises(ValueError):
        validate_charge_request(charge_request)


def test_request_hash_is_canonical_and_binds_card(charge_request):
    reordered = dict(reversed(list(charge_request.items())))
    assert request_hash(charge_request) == request_hash(reordered)
    changed = deepcopy(charge_request)
    changed["test_card_label"] = "TEST-DECLINE"
    assert request_hash(changed) != request_hash(charge_request)
