"""Coupon definitions, quotes, preview and redemption (Mhamad).

Implements the CONTRACTS.md interfaces that the checkout coordinator imports:

    quote_coupon(session, code, buyer_id, subtotal_cents, *, lock, now) -> CouponQuote
    redeem_coupon(session, quote, buyer_id, order_id) -> None

Nothing in this module commits or rolls back. Checkout (Abd Rahman) owns the single
marketplace commit; the Finance route commits its own coupon creation. Preview calls
quote_coupon with lock=False and writes nothing, so a preview never reserves a use.

Coupon rules (PDF "Coupons" and CONTRACTS.md):
- Valid only while valid_from <= now < valid_until, compared as timezone-aware UTC.
- uses_count < max_uses: the cap counts uses across ALL buyers.
- No earlier coupon_uses row for (coupon, buyer): each buyer uses a coupon once.
- Percentage discounts round half up to the cent and every discount is capped at the
  subtotal, using the shared helpers in pricing.py so preview and checkout agree.

Eligibility is decided in the locked quote, BEFORE the charge. redeem_coupon runs only
after an approved charge and does not re-judge dates: refusing then would leave a
charged buyer without an order. It keeps only the race-proof guards (conditional
counter update and the unique use rows), which cannot fail while the quote's row lock
is held, and which turn any contract violation into a rolled-back checkout.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from flask import current_app
from sqlalchemy import event, select, update
from sqlalchemy.exc import IntegrityError

from marketplace.audit import emit
from marketplace.models import Coupon, CouponUse
from marketplace.phone import promotion_phone_key
from marketplace.services.checkout_input import _items as parse_items  # Same item rules.
from marketplace.services.checkout_input import normalize_coupon_code
from marketplace.services.contracts import CouponQuote
from marketplace.services.errors import ConflictError, ValidationError
from marketplace.services.pricing import (
    MAX_CENTS,
    apply_discount,
    fixed_discount_cents,
    percentage_discount_cents,
    subtotal_cents,
)

CURRENCY = "USD"
COUPON_TYPES = frozenset({"percentage", "fixed"})
MAX_USES = 2_147_483_647  # coupons.max_uses is a 32-bit INTEGER column.
DEFINITION_FIELDS = frozenset({"code", "type", "value", "valid_from", "valid_until", "max_uses"})
PREVIEW_FIELDS = frozenset({"items", "coupon_code"})
# RFC 3339 with an explicit, in-range offset. Naive local times are ambiguous and rejected.
TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)\Z",
    re.ASCII,
)
# Far-edge years (0001, 9999) overflow when PostgreSQL renders them in a non-UTC
# session time zone, which would make the stored coupon unreadable.
MIN_YEAR, MAX_YEAR = 2000, 9000
# One message for unknown, expired and not-yet-valid codes: a guesser cannot tell
# whether a code exists but is outside its dates. An exhausted or already-used code
# answers 409 like checkout does; that only reveals a code that can no longer be used.
INVALID_COUPON = "This coupon is not valid."


@dataclass(frozen=True)
class CouponDefinition:
    code: str
    type: str
    value: int
    valid_from: datetime
    valid_until: datetime
    max_uses: int


@dataclass(frozen=True)
class CouponPreview:
    subtotal_cents: int
    discount_cents: int
    total_cents: int
    currency: str = CURRENCY


def as_utc(value):
    """SQLite returns naive values for timezone-aware columns; stored values are UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


# ---------------------------------------------------------------- Finance definitions


def _timestamp(value, name):
    if not isinstance(value, str) or not TIMESTAMP.fullmatch(value):
        raise ValidationError(f"{name} must be an RFC 3339 timestamp with a UTC offset.")
    try:
        parsed = datetime.fromisoformat(value).astimezone(UTC)
    except (ValueError, OverflowError):
        raise ValidationError(f"{name} is not a valid date and time.") from None
    if not MIN_YEAR <= parsed.year <= MAX_YEAR:
        raise ValidationError(f"{name} must be between the years {MIN_YEAR} and {MAX_YEAR}.")
    return parsed


def parse_coupon_definition(data):
    """Strict Finance input. The server sets id, uses_count and created_by itself."""
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    if set(data) != DEFINITION_FIELDS:
        raise ValidationError(
            "Send exactly code, type, value, valid_from, valid_until and max_uses."
        )
    code = normalize_coupon_code(data["code"])
    kind = data["type"]
    if not isinstance(kind, str) or kind not in COUPON_TYPES:
        raise ValidationError("type must be percentage or fixed.")
    value = data["value"]
    # type() check rejects bool, float and numeric strings alike.
    if kind == "percentage":
        if type(value) is not int or not 1 <= value <= 100:
            raise ValidationError("A percentage value must be a whole number from 1 to 100.")
    elif type(value) is not int or not 1 <= value <= MAX_CENTS:
        raise ValidationError("A fixed value must be positive integer cents.")
    valid_from = _timestamp(data["valid_from"], "valid_from")
    valid_until = _timestamp(data["valid_until"], "valid_until")
    if valid_until <= valid_from:
        raise ValidationError("valid_until must be later than valid_from.")
    max_uses = data["max_uses"]
    if type(max_uses) is not int or not 1 <= max_uses <= MAX_USES:
        raise ValidationError(f"max_uses must be an integer from 1 to {MAX_USES}.")
    return CouponDefinition(code, kind, value, valid_from, valid_until, max_uses)


def create_coupon(session, definition, created_by):
    """Add and flush a new coupon; the caller commits. Duplicate code is a 409."""
    if session.scalar(select(Coupon.id).where(Coupon.code == definition.code)) is not None:
        raise ConflictError("A coupon with this code already exists.")
    coupon = Coupon(
        code=definition.code,
        type=definition.type,
        value=definition.value,
        valid_from=definition.valid_from,
        valid_until=definition.valid_until,
        max_uses=definition.max_uses,
        uses_count=0,
        created_by=created_by,
    )
    session.add(coupon)
    try:
        session.flush()  # A concurrent create of the same code loses on the unique index.
    except IntegrityError:
        raise ConflictError("A coupon with this code already exists.") from None
    return coupon


# ---------------------------------------------------------------- quote (contract)


def _discount(coupon, subtotal):
    if coupon.type == "percentage":
        return percentage_discount_cents(subtotal, coupon.value)
    if coupon.type == "fixed":
        return fixed_discount_cents(subtotal, coupon.value)
    raise ValidationError(INVALID_COUPON)  # Unreachable while the CHECK constraint holds.


def quote_coupon(session, code, buyer_id, subtotal_cents, *, lock, now):
    """Decide eligibility and the discount. With lock=True the coupon row stays
    locked (FOR UPDATE) until the caller's transaction ends, so concurrent checkouts
    using the same coupon are serialized and each sees the previous one's committed use.
    """
    if code is None:
        return CouponQuote(coupon_id=None, discount_cents=0)
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise TypeError("now must be a timezone-aware datetime")
    if not isinstance(buyer_id, str) or not buyer_id:
        raise TypeError("buyer_id must be the authenticated buyer's ID")
    phone_key = promotion_phone_key(session, buyer_id)
    code = normalize_coupon_code(code)
    query = select(Coupon).where(Coupon.code == code).execution_options(populate_existing=True)
    if lock:
        query = query.with_for_update()
    coupon = session.scalars(query).one_or_none()
    now = now.astimezone(UTC)
    if coupon is None or not as_utc(coupon.valid_from) <= now < as_utc(coupon.valid_until):
        raise ValidationError(INVALID_COUPON)
    if coupon.uses_count >= coupon.max_uses:
        raise ConflictError("This coupon has no remaining uses.")
    used = session.scalar(
        select(CouponUse.id).where(CouponUse.coupon_id == coupon.id, CouponUse.buyer_id == buyer_id)
    )
    if (
        phone_key is not None
        and session.scalar(
            select(CouponUse.id).where(
                CouponUse.coupon_id == coupon.id, CouponUse.verified_phone_key == phone_key
            )
        )
        is not None
    ):
        raise ConflictError("This phone number has already used this coupon.")
    if used is not None:
        raise ConflictError("You have already used this coupon.")
    return CouponQuote(coupon_id=coupon.id, discount_cents=_discount(coupon, subtotal_cents))


# ---------------------------------------------------------------- redeem (contract)

# Queued (savepoint, fields) pairs; savepoint is the innermost SAVEPOINT open when
# redeem_coupon ran, or None when it ran directly in the outer transaction.
_PENDING_EVENTS = "coupon_redeemed_events"


# SQLAlchemy also fires after_commit/after_rollback when a SAVEPOINT is released or
# rolled back. Releasing a SAVEPOINT decides nothing; only the outermost commit emits.
# A rollback discards exactly the redemptions it undid: the outermost rollback undoes
# all of them, a SAVEPOINT rollback only those queued inside that SAVEPOINT.


def _emit_after_commit(session):
    """Audit only committed redemptions. Never raise out of a successful commit."""
    if session.in_nested_transaction():
        return
    for _savepoint, fields in session.info.pop(_PENDING_EVENTS, ()):
        try:
            emit("coupon_redeemed", **fields)
        except Exception:
            current_app.logger.error("Coupon redemption audit event could not be written.")


def _discard_after_rollback(session):
    if not session.in_nested_transaction():
        session.info.pop(_PENDING_EVENTS, None)


def _inside(transaction, savepoint):
    """True if `transaction` is `savepoint` or was opened inside it."""
    while transaction is not None:
        if transaction is savepoint:
            return True
        transaction = transaction.parent
    return False


def _discard_after_savepoint_rollback(session, previous_transaction):
    """A rolled-back SAVEPOINT undid the redemptions recorded inside it."""
    if not previous_transaction.nested or _PENDING_EVENTS not in session.info:
        return
    session.info[_PENDING_EVENTS] = [
        (savepoint, fields)
        for savepoint, fields in session.info[_PENDING_EVENTS]
        if not _inside(savepoint, previous_transaction)
    ]


def _audit_when_committed(session, **fields):
    if not event.contains(session, "after_commit", _emit_after_commit):
        event.listen(session, "after_commit", _emit_after_commit)
        event.listen(session, "after_rollback", _discard_after_rollback)
        event.listen(session, "after_soft_rollback", _discard_after_savepoint_rollback)
    savepoint = session.get_nested_transaction()
    session.info.setdefault(_PENDING_EVENTS, []).append((savepoint, fields))


def redeem_coupon(session, quote, buyer_id, order_id):
    """Record one use for an approved order inside the caller's transaction."""
    coupon_id = getattr(quote, "coupon_id", None)
    discount = getattr(quote, "discount_cents", None)
    if not isinstance(coupon_id, str) or type(discount) is not int or discount < 0:
        raise RuntimeError("redeem_coupon needs the quote returned by quote_coupon.")
    if not isinstance(buyer_id, str) or not isinstance(order_id, str):
        raise RuntimeError("redeem_coupon needs server-side buyer and order IDs.")
    counted = session.execute(
        update(Coupon)
        .where(Coupon.id == coupon_id, Coupon.uses_count < Coupon.max_uses)
        .values(uses_count=Coupon.uses_count + 1)
        .execution_options(synchronize_session=False)
    )
    if counted.rowcount != 1:
        raise ConflictError("This coupon has no remaining uses.")
    session.add(
        CouponUse(
            coupon_id=coupon_id,
            buyer_id=buyer_id,
            order_id=order_id,
            verified_phone_key=promotion_phone_key(session, buyer_id),
        )
    )
    try:
        session.flush()  # coupon_once_per_buyer and one use per order are DB constraints.
    except IntegrityError:
        raise ConflictError("You have already used this coupon.") from None
    _audit_when_committed(
        session,
        actor_id=buyer_id,
        action="checkout.create",
        resource_type="Coupon",
        resource_id=coupon_id,
        resource_ids=[order_id],
        amount_cents=discount,
        currency=CURRENCY,
    )


# ---------------------------------------------------------------- preview


def parse_preview_request(data):
    """Body: exactly items and coupon_code. Item rules are checkout's own parser."""
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    if set(data) != PREVIEW_FIELDS:
        raise ValidationError("Send only items and coupon_code.")
    return parse_items(data["items"]), normalize_coupon_code(data["coupon_code"])


def preview_coupon(session, buyer_id, items, products, code, *, now):
    """Read-only quote for products already loaded and authorized (P3) by the guard.

    Mirrors checkout's checks so the shown total is the one checkout would charge at
    current prices, but takes no locks and writes nothing. Not authoritative.
    """
    by_id = {product.id: product for product in products}
    if set(by_id) != {product_id for product_id, _ in items}:
        raise ValidationError("One or more products are unavailable.")
    if len({product.seller_id for product in products}) != 1:
        raise ValidationError("All products in an order must come from one seller.")
    if any(by_id[product_id].stock < quantity for product_id, quantity in items):
        raise ConflictError("Insufficient stock for one or more products.")
    subtotal = subtotal_cents(
        (by_id[product_id].price_cents, quantity) for product_id, quantity in items
    )
    quote = quote_coupon(session, code, buyer_id, subtotal, lock=False, now=now)
    discount, total = apply_discount(subtotal, quote.discount_cents)
    return CouponPreview(subtotal_cents=subtotal, discount_cents=discount, total_cents=total)
