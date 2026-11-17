"""TEST-ONLY stand-ins for teammates' checkout interfaces (docs/CONTRACTS.md).

They follow the agreed signatures and never commit, so the checkout coordinator can be
tested before Roua's inventory, Mhamad's coupon and Nour's gateway modules merge. They
are NOT the production implementations. When a real module lands, switch the matching
port in these tests to it so the integration tests exercise the real code.
"""

import threading
import time
import uuid
from datetime import UTC

from sqlalchemy import select, update

from marketplace.models import Coupon, CouponUse, Product
from marketplace.services.checkout import CheckoutPorts
from marketplace.services.contracts import CouponQuote
from marketplace.services.errors import ConflictError, ValidationError
from marketplace.services.pricing import fixed_discount_cents, percentage_discount_cents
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


def _aware(value):
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def quote_coupon(session, code, buyer_id, subtotal_cents, *, lock, now):
    if code is None:
        return CouponQuote(coupon_id=None, discount_cents=0)
    query = select(Coupon).where(Coupon.code == code).execution_options(populate_existing=True)
    if lock:
        query = query.with_for_update()
    coupon = session.scalars(query).one_or_none()
    if coupon is None or not _aware(coupon.valid_from) <= now < _aware(coupon.valid_until):
        raise ValidationError("This coupon is not valid.")
    if coupon.uses_count >= coupon.max_uses:
        raise ConflictError("This coupon has no remaining uses.")
    used = session.scalar(
        select(CouponUse.id).where(CouponUse.coupon_id == coupon.id, CouponUse.buyer_id == buyer_id)
    )
    if used:
        raise ConflictError("You have already used this coupon.")
    if coupon.type == "percentage":
        discount = percentage_discount_cents(subtotal_cents, coupon.value)
    else:
        discount = fixed_discount_cents(subtotal_cents, coupon.value)
    return CouponQuote(coupon_id=coupon.id, discount_cents=discount)


def redeem_coupon(session, quote, buyer_id, order_id):
    result = session.execute(
        update(Coupon)
        .where(Coupon.id == quote.coupon_id, Coupon.uses_count < Coupon.max_uses)
        .values(uses_count=Coupon.uses_count + 1)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise ConflictError("This coupon has no remaining uses.")
    session.add(CouponUse(coupon_id=quote.coupon_id, buyer_id=buyer_id, order_id=order_id))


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
