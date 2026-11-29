import io
import json
from uuid import uuid4

import pytest
import requests

from marketplace.services.errors import ConflictError
from marketplace.services.gateway_client import MAX_RESPONSE_BYTES, charge_gateway
from shared.payments import (
    PaymentVerificationError,
    canonical_json,
    request_hash,
    signed_result,
)
from tests.test_gateway import AUTH, PAYLOAD, SIGNING_KEY, TOKEN


@pytest.fixture
def upstream(app, monkeypatch):
    app.config.update(
        GATEWAY_URL="http://gateway:5001/",
        GATEWAY_API_TOKEN=TOKEN,
        PAYMENT_SIGNING_KEY=SIGNING_KEY,
    )

    def set_reply(status, body):
        def send(adapter, request, **kwargs):
            assert request.url == "http://gateway:5001/api/charges"
            assert request.method == "POST"
            assert request.headers["Authorization"] == AUTH["Authorization"]
            assert json.loads(request.body) == PAYLOAD
            assert kwargs == {
                "timeout": (2, 5),
                "stream": True,
                "verify": True,
            }
            if isinstance(body, Exception):
                raise body
            response = requests.Response()
            response.status_code = status
            response.raw = io.BytesIO(body)
            return response

        monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)

    return set_reply


def payment(**changes):
    return {
        "protocol_version": 1,
        "charge_id": str(uuid4()),
        "status": "Approved",
        "amount_cents": PAYLOAD["amount_cents"],
        "currency": PAYLOAD["currency"],
        "idempotency_key": PAYLOAD["idempotency_key"],
        "request_hash": request_hash(PAYLOAD),
        **changes,
    }


@pytest.mark.parametrize("status", ["Approved", "Declined"])
def test_client_returns_verified_fields_only(app, upstream, status):
    expected = payment(status=status)
    upstream(200, canonical_json(signed_result(expected, SIGNING_KEY)))
    with app.app_context():
        assert charge_gateway(PAYLOAD) == expected


@pytest.mark.parametrize(
    "changes",
    [
        {"protocol_version": True},
        {"charge_id": "invalid"},
        {"status": "Paid"},
        {"amount_cents": 1},
        {"currency": "EUR"},
        {"idempotency_key": "different-test-key"},
        {"request_hash": "0" * 64},
        {"extra": "field"},
    ],
)
def test_client_rejects_signed_but_invalid_bindings(app, upstream, changes):
    upstream(200, canonical_json(signed_result(payment(**changes), SIGNING_KEY)))
    with app.app_context(), pytest.raises(PaymentVerificationError):
        charge_gateway(PAYLOAD)


def test_client_rejects_altered_signed_payment(app, upstream):
    envelope = signed_result(payment(), SIGNING_KEY)
    envelope["payment"]["status"] = "Declined"
    upstream(200, canonical_json(envelope))
    with app.app_context(), pytest.raises(PaymentVerificationError):
        charge_gateway(PAYLOAD)


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (200, b"not JSON"),
        (200, b'{"payment":{},"signature":"","signature":""}'),
        (200, b'{"payment":{}}'),
        (200, b" " * (MAX_RESPONSE_BYTES + 1)),
        (201, b""),
        (307, b""),
        (401, b""),
        (500, b""),
        (0, requests.Timeout("private upstream detail")),
        (0, requests.ConnectionError("private upstream detail")),
    ],
    ids=[
        "malformed",
        "duplicate-field",
        "missing-signature",
        "oversized",
        "unexpected-success",
        "redirect",
        "unauthorized",
        "server-error",
        "timeout",
        "connection-error",
    ],
)
def test_client_fails_closed_on_bad_response_or_transport(app, upstream, status, body):
    upstream(status, body)
    with app.app_context(), pytest.raises(PaymentVerificationError) as exc_info:
        charge_gateway(PAYLOAD)
    assert "private upstream detail" not in str(exc_info.value)


def test_client_maps_conflict_without_echoing_upstream_body(app, upstream):
    upstream(409, b"private upstream detail")
    with app.app_context(), pytest.raises(ConflictError) as exc_info:
        charge_gateway(PAYLOAD)
    assert "private upstream detail" not in str(exc_info.value)


def test_client_rejects_missing_credentials_before_network(app, upstream):
    app.config["PAYMENT_SIGNING_KEY"] = None
    with app.app_context(), pytest.raises(PaymentVerificationError, match="credentials"):
        charge_gateway(PAYLOAD)
