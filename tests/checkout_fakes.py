"""Test-only gateway plus checkout ports using real inventory and coupon services.

The fake combines the gateway server and marketplace client in memory. These
checkout tests do not establish real gateway persistence or end-to-end integration.
"""

import threading
import time
import uuid

from marketplace.services.checkout import CheckoutPorts
from marketplace.services.coupons import quote_coupon, redeem_coupon  # Real module.
from marketplace.services.errors import ConflictError
from marketplace.services.inventory import decrement_stock, load_checkout_products
from shared.payments import request_hash, signed_result, verify_result

SIGNING_KEY = "checkout-test-response-signing-key-" * 2


class FakeGateway:
    """Gateway service + marketplace client in one object.

    Server side: persisted-by-key idempotency, approve/decline by exact label, HMAC
    signed result. Client side: shared.payments.verify_result, exactly as Nour's
    charge_gateway must do. `tamper` edits the signed envelope in transit (attacker).
    """

    def __init__(self, *, tamper=None, delay=0.0, fixed_charge_id=None):
        self.charges = {}
        self.calls = 0
        self.tamper = tamper
        self.delay = delay
        self.fixed_charge_id = fixed_charge_id
        self._lock = threading.Lock()

    def respond(self, payload):
        fingerprint = request_hash(payload)
        with self._lock:
            self.calls += 1
            stored = self.charges.get(payload["idempotency_key"])
            if stored is not None:
                if stored["request_hash"] != fingerprint:
                    raise ConflictError("Gateway idempotency key reused with another request.")
                payment = stored
            else:
                payment = {
                    "protocol_version": 1,
                    "charge_id": self.fixed_charge_id or str(uuid.uuid4()),
                    "status": "Approved"
                    if payload["test_card_label"] == "TEST-APPROVE"
                    else "Declined",
                    "amount_cents": payload["amount_cents"],
                    "currency": payload["currency"],
                    "idempotency_key": payload["idempotency_key"],
                    "request_hash": fingerprint,
                }
                self.charges[payload["idempotency_key"]] = payment
        return signed_result(dict(payment), SIGNING_KEY)

    def charge_gateway(self, payload):
        envelope = self.respond(payload)
        if self.delay:
            time.sleep(self.delay)  # Widen the window while row locks are held.
        if self.tamper is not None:
            envelope = self.tamper(envelope)
        return verify_result(envelope, payload, SIGNING_KEY)


def ports(gateway=None, **overrides):
    gateway = gateway or FakeGateway()
    values = {
        "load_checkout_products": load_checkout_products,
        "decrement_stock": decrement_stock,
        "quote_coupon": quote_coupon,
        "redeem_coupon": redeem_coupon,
        "charge_gateway": gateway.charge_gateway,
    }
    values.update(overrides)
    return CheckoutPorts(**values)
