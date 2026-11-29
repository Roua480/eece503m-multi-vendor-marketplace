"""Version 1 gateway protocol. Nour owns integration and any future changes."""

import hashlib
import hmac
import json
import uuid

REQUEST_FIELDS = {"test_card_label", "amount_cents", "currency", "idempotency_key"}
PAYMENT_FIELDS = {
    "protocol_version",
    "charge_id",
    "status",
    "amount_cents",
    "currency",
    "idempotency_key",
    "request_hash",
}
MAX_CENTS = 9_000_000_000_000


class PaymentVerificationError(ValueError):
    pass


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def parse_payment_json(raw):
    """Decode UTF-8 JSON without ambiguous fields or non-JSON constants."""

    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("Duplicate payment JSON field")
        return fields

    def invalid_constant(_):
        raise ValueError("Invalid payment JSON constant")

    return json.loads(
        raw.decode("utf-8"), object_pairs_hook=unique_fields, parse_constant=invalid_constant
    )


def validate_charge_request(payload):
    if not isinstance(payload, dict) or set(payload) != REQUEST_FIELDS:
        raise ValueError("Invalid charge fields")
    if not isinstance(payload["test_card_label"], str) or payload["test_card_label"] not in {
        "TEST-APPROVE",
        "TEST-DECLINE",
    }:
        raise ValueError("Unsupported test card label")
    if type(payload["amount_cents"]) is not int or not 0 <= payload["amount_cents"] <= MAX_CENTS:
        raise ValueError("Invalid amount")
    if payload["currency"] != "USD":
        raise ValueError("Unsupported currency")
    key = payload["idempotency_key"]
    if (
        not isinstance(key, str)
        or not 16 <= len(key) <= 128
        or not key.isascii()
        or not all(c.isalnum() or c in "-_" for c in key)
    ):
        raise ValueError("Invalid idempotency key")


def request_hash(payload):
    validate_charge_request(payload)
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def signed_result(payload, key):
    if not isinstance(key, str) or len(key) < 32:
        raise ValueError("A signing key of at least 32 characters is required")
    signature = hmac.new(key.encode("utf-8"), canonical_json(payload), hashlib.sha256).hexdigest()
    return {"payment": payload, "signature": signature}


def verify_result(envelope, expected_request, signing_key):
    """Return the trusted payload only after checking every signed binding."""
    try:
        validate_charge_request(expected_request)
        if not isinstance(envelope, dict) or set(envelope) != {"payment", "signature"}:
            raise ValueError("Invalid envelope")
        payment = envelope["payment"]
        signature = envelope["signature"]
        if not isinstance(payment, dict) or set(payment) != PAYMENT_FIELDS:
            raise ValueError("Invalid payment fields")
        if not isinstance(signature, str) or len(signature) != 64:
            raise ValueError("Invalid signature")
        expected_signature = signed_result(payment, signing_key)["signature"]
        if not hmac.compare_digest(signature, expected_signature):
            raise ValueError("Signature mismatch")
        if type(payment["protocol_version"]) is not int or payment["protocol_version"] != 1:
            raise ValueError("Unsupported protocol")
        if payment["status"] not in {"Approved", "Declined"}:
            raise ValueError("Invalid result status")
        if str(uuid.UUID(payment["charge_id"])) != payment["charge_id"]:
            raise ValueError("Invalid charge ID")
        if (
            type(payment["amount_cents"]) is not int
            or payment["amount_cents"] != expected_request["amount_cents"]
        ):
            raise ValueError("Amount mismatch")
        for field in ("currency", "idempotency_key"):
            if payment[field] != expected_request[field]:
                raise ValueError(f"{field} mismatch")
        if payment["request_hash"] != request_hash(expected_request):
            raise ValueError("Request mismatch")
        return payment
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise PaymentVerificationError("Gateway result could not be verified") from exc
