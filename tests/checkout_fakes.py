"""TEST-ONLY stand-ins for teammates' checkout interfaces (docs/CONTRACTS.md).

They follow the agreed signatures and never commit, so the checkout coordinator can be
tested before Roua's inventory and Nour's gateway modules merge. They are NOT the
production implementations. When a real module lands, switch the matching port in these
tests to it so the integration tests exercise the real code.

Coupons are already switched: `ports()` uses Mhamad's real
marketplace.services.coupons quote_coupon/redeem_coupon, so every checkout and
PostgreSQL race test that sends a coupon exercises the production coupon code.
"""

import threading
import time
import uuid

from sqlalchemy import select, update

from marketplace.models import Product
from marketplace.services.checkout import CheckoutPorts
from marketplace.services.coupons import quote_coupon, redeem_coupon  # Real module.
from marketplace.services.errors import ConflictError, ValidationError
from shared.payments import request_hash, signed_result, verify_result

SIGNING_KEY = "checkout-test-response-signing-key-" * 2


def load_checkout_products(session, items, *, lock):
    ids = [item["product_id"] for item in items]
    assert ids == sorted(ids) and len(set(ids)) == len(ids), "coordinator sends sorted unique IDs"
    query = (
        select(Product)
        .where(Product.id.in_(ids))
        .order_by(Product.id)
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    products = list(session.scalars(query))
    if len(products) != len(ids):
        raise ValidationError("One or more products are unavailable.")
    wanted = {item["product_id"]: item["quantity"] for item in items}
    for product in products:
        if product.status != "Published":
            raise ValidationError("One or more products are unavailable.")
        if product.stock < wanted[product.id]:
            raise ConflictError("Insufficient stock for one or more products.")
    return products


def decrement_stock(session, products, items):
    wanted = {item["product_id"]: item["quantity"] for item in items}
    for product in products:
        result = session.execute(
            update(Product)
            .where(Product.id == product.id, Product.stock >= wanted[product.id])
            .values(stock=Product.stock - wanted[product.id])
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise ConflictError("Insufficient stock for one or more products.")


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
