"""Call the internal gateway and expose only verified payment fields."""

import requests
from flask import current_app

from marketplace.services.contracts import VerifiedPayment
from marketplace.services.errors import ConflictError
from shared.payments import (
    PaymentVerificationError,
    parse_payment_json,
    validate_charge_request,
    verify_result,
)

MAX_RESPONSE_BYTES = 64 * 1024


def charge_gateway(request_payload) -> VerifiedPayment:
    config = current_app.config
    url = config["GATEWAY_URL"]
    token = config["GATEWAY_API_TOKEN"]
    signing_key = config["PAYMENT_SIGNING_KEY"]
    if not isinstance(url, str) or not url:
        raise PaymentVerificationError("Gateway URL is unavailable.")
    if any(not isinstance(secret, str) or len(secret) < 32 for secret in (token, signing_key)):
        raise PaymentVerificationError("Gateway credentials are unavailable.")

    try:
        validate_charge_request(request_payload)
    except ValueError:
        raise PaymentVerificationError("Gateway request was invalid.") from None

    try:
        with requests.Session() as session:
            # Avoid ambient proxy and netrc configuration for this service call.
            session.trust_env = False
            request = session.prepare_request(
                requests.Request(
                    "POST",
                    url.rstrip("/") + "/api/charges",
                    json=request_payload,
                    headers={"Authorization": f"Bearer {token}"},
                )
            )
            # Session.send prepares Response.next and can read redirect bodies
            # even when automatic redirects are disabled.
            with session.get_adapter(request.url).send(
                request,
                timeout=(2, 5),
                stream=True,
                verify=True,
            ) as response:
                if response.status_code == 409:
                    raise ConflictError("Gateway charge key was already used for another request.")
                if response.status_code != 200:
                    raise PaymentVerificationError("Gateway returned an unexpected status.")
                body = bytearray()
                for chunk in response.iter_content(chunk_size=4096):
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise PaymentVerificationError("Gateway response exceeded the size limit.")
                try:
                    envelope = parse_payment_json(body)
                except (ValueError, RecursionError):
                    raise PaymentVerificationError("Gateway response was not valid JSON.") from None
    except requests.RequestException:
        raise PaymentVerificationError("Gateway request failed.") from None

    return verify_result(envelope, request_payload, signing_key)
