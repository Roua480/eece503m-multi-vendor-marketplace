"""Strict checkout request parsing and idempotency fingerprints (Abd Rahman).

The client may send ONLY product IDs, quantities, a shipping address, an optional
coupon code, a test card label and an idempotency key. Anything else, including
prices, totals, discounts, seller/buyer IDs or a payment status, is rejected.
"""

import hashlib
import re
import uuid
from dataclasses import dataclass

from marketplace.services.errors import ValidationError
from shared.http import valid_unicode_text
from shared.payments import canonical_json

REQUIRED_FIELDS = frozenset({"items", "shipping_address", "test_card_label", "idempotency_key"})
OPTIONAL_FIELDS = frozenset({"coupon_code"})
ITEM_FIELDS = frozenset({"product_id", "quantity"})
CARD_LABELS = frozenset({"TEST-APPROVE", "TEST-DECLINE"})
MAX_ITEMS = 100
MAX_QUANTITY = 1_000_000
MAX_ADDRESS = 1000
IDEMPOTENCY_KEY = re.compile(r"[A-Za-z0-9_-]{16,128}\Z", re.ASCII)
COUPON_CODE = re.compile(r"[A-Z0-9_-]{1,40}\Z", re.ASCII)
# C0 controls except newline, plus DEL. NUL would also break PostgreSQL text columns.
CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")


@dataclass(frozen=True)
class CheckoutRequest:
    items: tuple[tuple[str, int], ...]  # (product_id, quantity), sorted by product_id
    shipping_address: str
    coupon_code: str | None
    test_card_label: str
    idempotency_key: str

    @property
    def product_ids(self):
        return [product_id for product_id, _ in self.items]

    def item_dicts(self):
        """Contract shape passed to inventory helpers: unique, validated, sorted by ID."""
        return [{"product_id": pid, "quantity": qty} for pid, qty in self.items]


def _product_id(value):
    try:
        valid = isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        valid = False
    if not valid:
        raise ValidationError("Product IDs must be lowercase UUID strings.")
    return value


def _items(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_ITEMS:
        raise ValidationError(f"Provide between 1 and {MAX_ITEMS} items.")
    parsed = {}
    for item in value:
        if not isinstance(item, dict) or set(item) != ITEM_FIELDS:
            raise ValidationError("Each item must contain product_id and quantity only.")
        product_id = _product_id(item["product_id"])
        quantity = item["quantity"]
        # type() check rejects bool, float, numeric strings and big decimals alike.
        if type(quantity) is not int or not 1 <= quantity <= MAX_QUANTITY:
            raise ValidationError("Quantities must be positive integers within the limit.")
        if product_id in parsed:
            raise ValidationError("Duplicate product IDs are not allowed.")
        parsed[product_id] = quantity
    return tuple(sorted(parsed.items()))


def _address(value):
    if not valid_unicode_text(value):
        raise ValidationError("Shipping address must be text.")
    address = value.replace("\r\n", "\n").strip()
    if not 1 <= len(address) <= MAX_ADDRESS:
        raise ValidationError(f"Shipping address must be 1 to {MAX_ADDRESS} characters.")
    if CONTROL.search(address):
        raise ValidationError("Shipping address contains invalid control characters.")
    return address


def normalize_coupon_code(value):
    """Contract normalization: strip, uppercase, ASCII [A-Z0-9_-], 1-40 characters."""
    if not isinstance(value, str) or not value.isascii():
        raise ValidationError("Coupon code is invalid.")
    code = value.strip().upper()
    if not COUPON_CODE.fullmatch(code):
        raise ValidationError("Coupon code is invalid.")
    return code


def parse_checkout_request(data):
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    keys = set(data)
    if not REQUIRED_FIELDS <= keys or keys - REQUIRED_FIELDS - OPTIONAL_FIELDS:
        raise ValidationError(
            "Send only items, shipping_address, test_card_label, idempotency_key "
            "and an optional coupon_code."
        )
    label = data["test_card_label"]
    if not isinstance(label, str) or label not in CARD_LABELS:
        raise ValidationError("test_card_label must be TEST-APPROVE or TEST-DECLINE.")
    key = data["idempotency_key"]
    if not isinstance(key, str) or not IDEMPOTENCY_KEY.fullmatch(key):
        raise ValidationError("idempotency_key must be 16-128 characters of A-Z, a-z, 0-9, _ or -.")
    coupon = normalize_coupon_code(data["coupon_code"]) if "coupon_code" in data else None
    return CheckoutRequest(
        items=_items(data["items"]),
        shipping_address=_address(data["shipping_address"]),
        coupon_code=coupon,
        test_card_label=label,
        idempotency_key=key,
    )


def request_fingerprint(request):
    """SHA-256 of every normalized input except the key itself (the key is the scope)."""
    body = {
        "coupon_code": request.coupon_code,
        "items": [[product_id, quantity] for product_id, quantity in request.items],
        "shipping_address": request.shipping_address,
        "test_card_label": request.test_card_label,
    }
    return hashlib.sha256(canonical_json(body)).hexdigest()


def gateway_idempotency_key(buyer_id, idempotency_key, fingerprint):
    """Contract derivation: buyer-scoped AND bound to the exact checkout request.

    Two buyers' keys never collide, and a modified checkout can never obtain the gateway's
    stored charge for the original request under the same client key (T12/T40).
    """
    return hashlib.sha256(f"{buyer_id}:{idempotency_key}:{fingerprint}".encode()).hexdigest()
