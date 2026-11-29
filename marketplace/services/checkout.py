"""Checkout transaction coordinator (Member 4, Abd Rahman).

Implements `checkout(user, payload) -> CheckoutResult` from docs/CONTRACTS.md. This
module is the ONLY place that commits the marketplace checkout transaction. Stock,
coupon and gateway work is delegated to the owners' contract interfaces, which are
called with the same request Session and must never commit:

    load_checkout_products / decrement_stock   marketplace.services.inventory      (Roua)
    quote_coupon / redeem_coupon               marketplace.services.coupons        (Mhamad)
    charge_gateway                             marketplace.services.gateway_client (Nour)

Until an owner's module is merged, checkout answers 501 instead of guessing at that
owner's logic. Tests inject contract-conforming fakes via app.extensions["checkout_ports"].

Order of operations (each step is required by the PDF or CONTRACTS.md):
 1. Strictly parse the body; the client never supplies prices, totals or status.
 2. Replay or reject a reused (buyer, idempotency key) before doing anything else.
 3. Durably bind the key to the request fingerprint (own commit, before any lock or
    charge), so a rollback after a charge cannot erase it (T12/T40). Then lock that
    row; a concurrent twin waits on it and replays. The creating request holds a short
    lease: duplicates wait instead of resuming while it is valid. If the creator stops
    before payment it RETIRES the attempt (the key can never be charged) and only then
    reports payment_attempted=false. Otherwise unchanged retries resume. A binding is
    never deleted (independent review M1).
 4. Expire the identity map, lock the buyer (FOR SHARE) and products (FOR UPDATE,
    sorted ID order), then re-run central authorization (P3) on those fresh rows.
 5. One seller, enough stock, server-side subtotal, locked coupon quote, capped discount.
 6. Charge with a gateway key bound to the buyer AND the request fingerprint; accept
    only a verified result whose
    amount, currency, key and request hash match what THIS server computed.
 7. Approved: Paid order + items + Payment, decrement stock, redeem coupon.
    Declined: Failed order + items + Payment; stock and coupon untouched.
 8. Bind the attempt to the order and commit once. Audit only after the commit.
"""

import dataclasses
import importlib
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, timedelta

from flask import current_app
from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError, OperationalError

from marketplace.audit import authorization_decision, emit, order_state_change, payment_event
from marketplace.auth import valid_session
from marketplace.models import (
    CheckoutAttempt,
    Coupon,
    CouponUse,
    Order,
    OrderItem,
    Payment,
    Product,
    User,
    db,
)
from marketplace.policy import authorize
from marketplace.services.checkout_input import (
    gateway_idempotency_key,
    parse_checkout_request,
    request_fingerprint,
)
from marketplace.services.contracts import CheckoutResult, CouponQuote
from marketplace.services.errors import AuthorizationDenied, ConflictError, ValidationError
from marketplace.services.pricing import apply_discount, subtotal_cents
from shared.identifiers import utcnow
from shared.payments import PAYMENT_FIELDS, PaymentVerificationError, request_hash

CURRENCY = "USD"
# Creator lease (T12/T40): until it expires no duplicate may take the attempt over. The
# clock only decides WHEN a takeover may happen; safety rests on the fencing token.
ATTEMPT_LEASE = timedelta(seconds=60)
# Upper bound on how long a same-key duplicate waits (row lock included) before a 409.
LEASE_WAIT_SECONDS = 5.0
LEASE_POLL_SECONDS = 0.05
IN_PROGRESS = "This checkout is still being processed. Retry shortly."


class CheckoutUnavailable(RuntimeError):
    """A teammate's contract module is not merged yet (HTTP 501, honest stub)."""


class AttemptRetired(ConflictError):
    """The key's attempt was closed before any payment; it can never be charged (409)."""


class GatewayConflict(ConflictError):
    """The gateway refused the key because it was used with a different request (409)."""


@dataclass(frozen=True)
class CheckoutPorts:
    """The owners' contract functions. None means 'not merged yet'."""

    load_checkout_products: Callable | None = None
    decrement_stock: Callable | None = None
    quote_coupon: Callable | None = None
    redeem_coupon: Callable | None = None
    charge_gateway: Callable | None = None


PORT_MODULES = {
    "load_checkout_products": "marketplace.services.inventory",
    "decrement_stock": "marketplace.services.inventory",
    "quote_coupon": "marketplace.services.coupons",
    "redeem_coupon": "marketplace.services.coupons",
    "charge_gateway": "marketplace.services.gateway_client",
}


def _optional_import(module_name, attribute):
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name == module_name:
            return None  # The owner's module has not landed yet.
        raise  # A broken import INSIDE an existing module must surface, not hide as 501.
    return getattr(module, attribute, None)


def resolve_ports(app):
    # Test-only injection: a production app can never swap in an unverified gateway.
    injected = app.extensions.get("checkout_ports") if app.testing else None
    if injected is not None:
        return injected
    return CheckoutPorts(
        **{name: _optional_import(module, name) for name, module in PORT_MODULES.items()}
    )


def _require_ports(ports, request):
    needed = ["load_checkout_products", "decrement_stock", "charge_gateway"]
    if request.coupon_code is not None:
        needed += ["quote_coupon", "redeem_coupon"]
    if not all(callable(getattr(ports, name, None)) for name in needed):
        raise CheckoutUnavailable("Checkout dependencies are not merged yet.")


_HELPER_ACTIVE = "checkout_helper_active"
_HELPER_COMMITTED = "checkout_helper_committed"


def _refuse_helper_commit(session):
    """before_commit hook: a helper's commit is BLOCKED, so nothing partial persists."""
    if session.info.get(_HELPER_ACTIVE):
        session.info[_HELPER_COMMITTED] = True
        raise RuntimeError("Checkout helpers must not commit the coordinator's transaction.")


def _in_transaction(session, function, *args, **kwargs):
    """Call a helper; refuse any commit it attempts and detect any rollback it does."""
    if not event.contains(session, "before_commit", _refuse_helper_commit):
        event.listen(session, "before_commit", _refuse_helper_commit)
    transaction = session.get_transaction()
    session.info[_HELPER_ACTIVE] = True
    session.info.pop(_HELPER_COMMITTED, None)
    try:
        result = function(*args, **kwargs)
    finally:
        session.info[_HELPER_ACTIVE] = False
    # Even if a helper swallowed the refusal, its commit attempt still aborts checkout.
    if session.info.pop(_HELPER_COMMITTED, False) or session.get_transaction() is not transaction:
        raise RuntimeError("A checkout helper tried to end the coordinator's transaction.")
    return result


# ---------------------------------------------------------------- idempotency


def _find_attempt(session, buyer_id, idempotency_key, *, lock=False):
    query = (
        select(CheckoutAttempt)
        .where(
            CheckoutAttempt.buyer_id == buyer_id,
            CheckoutAttempt.idempotency_key == idempotency_key,
        )
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    return session.scalars(query).one_or_none()


def _aware(value):
    return value if value is None or value.tzinfo else value.replace(tzinfo=UTC)


def _lease_active(attempt):
    expires = _aware(attempt.lease_expires_at)
    return expires is not None and expires > utcnow()


def _resolve_attempt(session, attempt, buyer_id, fingerprint):
    """Replay a finished attempt; None means it is bound to THIS request but unresolved."""
    if attempt.retired_at is not None:
        raise AttemptRetired(
            "This checkout was closed without payment. Start a new checkout to pay."
        )
    if attempt.request_hash != fingerprint:
        raise ConflictError("This idempotency key was already used for a different checkout.")
    if attempt.order_id is None:
        return None
    order = session.get(Order, attempt.order_id)
    if order is None or order.buyer_id != buyer_id:
        raise ConflictError("This checkout is still being processed. Retry shortly.")
    return CheckoutResult(order=order, replayed=True)


def _reserve(session, buyer_id, idempotency_key, fingerprint):
    """Durably bind (buyer, key) to this request's fingerprint BEFORE any lock or charge.

    The row is committed on its own, so a later rollback (even after the gateway has
    charged) cannot erase it (T12/T40). Returns this request's secret lease token, or
    None when a concurrent request bound the same key first; the caller then re-reads it.
    """
    token = uuid.uuid4().hex
    attempt = CheckoutAttempt(
        buyer_id=buyer_id,
        idempotency_key=idempotency_key,
        request_hash=fingerprint,
        lease_token=token,
        lease_expires_at=utcnow() + ATTEMPT_LEASE,
    )
    session.add(attempt)
    # This early commit must persist ONLY the binding, never pending work from elsewhere.
    pending = (set(session.new) - {attempt}) | set(session.dirty) | set(session.deleted)
    if pending:
        raise RuntimeError("Unexpected pending changes before the checkout binding commit.")
    try:
        session.commit()
    except IntegrityError:
        session.rollback()  # PostgreSQL aborts the transaction after a unique violation.
        return None
    return token  # Proof of creation; only this request knows it.


def _lock_timed_out(exc):
    code = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
    return code == "55P03"  # PostgreSQL lock_not_available (lock_timeout).


def _lock_attempt_until(session, buyer_id, idempotency_key, deadline):
    """Lock the attempt row, waiting no later than the deadline (bounded, review Low 3)."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ConflictError(IN_PROGRESS)
    postgres = session.get_bind().dialect.name == "postgresql"
    if postgres:  # SET LOCAL: this transaction only; reset right after the attempt lock.
        session.execute(
            text("SELECT set_config('lock_timeout', :limit, true)"),
            {"limit": f"{max(1, int(remaining * 1000))}ms"},
        )
    try:
        attempt = _find_attempt(session, buyer_id, idempotency_key, lock=True)
    except OperationalError as exc:
        if _lock_timed_out(exc):
            raise ConflictError(IN_PROGRESS) from None
        raise
    if postgres:  # Buyer/product/coupon locks keep the normal (unbounded) behaviour.
        session.execute(text("SET LOCAL lock_timeout = DEFAULT"))
    return attempt


def _lock_resolved_attempt(session, buyer_id, idempotency_key, fingerprint, lease_token):
    """Lock the attempt row and decide this request's role.

    Returns (replay, owns_lease, attempt). The creator owns the attempt while its fencing
    token is still on the row. A same-key duplicate never charges behind it: it waits
    (bounded), and only once the lease has expired does it take over, COMMITTING the
    token removal before any charge. The creator then knows, without any clock, that it
    no longer owns the attempt and must not report payment_attempted=false.
    """
    deadline = time.monotonic() + LEASE_WAIT_SECONDS
    while True:
        attempt = _lock_attempt_until(session, buyer_id, idempotency_key, deadline)
        if attempt is None:
            raise ConflictError(IN_PROGRESS)
        replayed = _resolve_attempt(session, attempt, buyer_id, fingerprint)
        if replayed is not None:
            return replayed, False, attempt
        if attempt.lease_token is None and not _lease_active(attempt):
            return None, False, attempt  # Nobody holds it: resuming is safe (T40).
        if lease_token is not None and attempt.lease_token == lease_token:
            return None, True, attempt  # Created by this request and never taken over.
        # A live lease without a token is a creator from before migration 0005: held.
        if not _lease_active(attempt):
            attempt.lease_token = None  # Takeover (fencing): committed before any charge.
            attempt.lease_expires_at = None
            pending = set(session.new) | (set(session.dirty) - {attempt}) | set(session.deleted)
            if pending:  # Like the binding commit: this commit persists the attempt only.
                raise RuntimeError("Unexpected pending changes before the takeover commit.")
            session.commit()
            continue
        if time.monotonic() >= deadline:
            raise ConflictError(IN_PROGRESS)
        session.rollback()  # Release the row so the creator can finish, then look again.
        time.sleep(LEASE_POLL_SECONDS)


def _locked_attempt_by_id(session, attempt_id):
    return session.scalars(
        select(CheckoutAttempt)
        .where(CheckoutAttempt.id == attempt_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()


def _retire(session, attempt_id, lease_token):
    """Close a creator's attempt that stopped before dispatch. True only when it is certain.

    The token is still the creator's, so no request has taken the attempt over: no charge
    exists under this key, and none can ever be made (retired keys are refused).
    """
    try:
        attempt = _locked_attempt_by_id(session, attempt_id)
        if (
            attempt is None
            or attempt.order_id is not None
            or attempt.retired_at is not None
            or attempt.lease_token != lease_token
        ):
            session.rollback()
            return False
        attempt.retired_at = utcnow()
        attempt.lease_token = None
        attempt.lease_expires_at = None
        session.commit()
        return True
    except Exception:
        session.rollback()
        current_app.logger.error("Checkout attempt could not be retired.")
        return False


def _release_unowned_token(session, buyer_id, idempotency_key, lease_token):
    """The creator failed before it could own its attempt (for example its bounded lock
    wait timed out). Release its token so retries need not wait for the lease to expire.
    The token match makes this safe: an intact token proves nobody took over."""
    try:
        deadline = time.monotonic() + LEASE_WAIT_SECONDS
        attempt = _lock_attempt_until(session, buyer_id, idempotency_key, deadline)
        if attempt is not None and attempt.lease_token == lease_token:
            attempt.lease_token = None
            attempt.lease_expires_at = None
            session.commit()
        else:
            session.rollback()
    except Exception:
        session.rollback()
        current_app.logger.error("Checkout attempt lease could not be released.")


def _end_lease(session, attempt_id, lease_token):
    """After any other creator outcome, let an unchanged retry resume immediately."""
    try:
        attempt = _locked_attempt_by_id(session, attempt_id)
        if attempt is not None and attempt.lease_token == lease_token:
            attempt.lease_token = None
            attempt.lease_expires_at = None
            session.commit()
        else:
            session.rollback()
    except Exception:
        session.rollback()
        current_app.logger.error("Checkout attempt lease could not be ended.")


# ---------------------------------------------------------------- locked checks


def _lock_actor(session, buyer_id):
    # FOR SHARE: an Admin suspension waits until this checkout ends, never interleaves.
    actor = session.scalars(
        select(User)
        .where(User.id == buyer_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    ).one_or_none()
    _require_valid_session(actor, buyer_id)
    return actor


def _lock_seller(session, seller_id):
    # FOR SHARE, like the Buyer: an Admin suspension of this Seller (FOR UPDATE) either
    # committed before this lock, and is read fresh here, or waits until checkout ends.
    return session.scalars(
        select(User)
        .where(User.id == seller_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    ).one_or_none()


def _lock_buyer_and_sellers(session, buyer_id, items):
    """Lock the Buyer and the Sellers of the requested products, FOR SHARE (T42).

    Rows are taken in ascending user ID order, the order Admin operations use for their
    FOR UPDATE locks, so an Admin who is also a Seller cannot deadlock with checkout.
    A product's seller_id is fixed at creation, so this unlocked read stays valid.
    """
    product_ids = [product_id for product_id, _ in items]
    seller_ids = set(session.scalars(select(Product.seller_id).where(Product.id.in_(product_ids))))
    actor, sellers = None, {}
    for user_id in sorted({buyer_id, *seller_ids}):
        if user_id == buyer_id:
            actor = _lock_actor(session, buyer_id)
        else:
            sellers[user_id] = _lock_seller(session, user_id)
    if actor is not None:
        sellers.setdefault(buyer_id, actor)  # Self-purchase is denied by P3 anyway.
    return actor, sellers


def _require_active_seller(buyer_id, products, sellers):
    """T42: never sell a suspended Seller's products, whatever the cart or page showed."""
    seller_id = products[0].seller_id
    seller = sellers.get(seller_id)
    if seller is None or seller.suspended:
        authorization_decision(
            actor_id=buyer_id,
            action="checkout.create",
            allowed=False,
            policy="T42",
            reason="seller_suspended",
            resource_type="Product",
            resource_ids=sorted(product.id for product in products),
        )
        raise AuthorizationDenied()


def _require_valid_session(actor, buyer_id, *, action="checkout.create"):
    # The HTTP guard can precede logout/password/phone changes or a lock wait.
    # Recheck the signed session against the fresh Buyer row before charging.
    if not valid_session(actor):
        authorization_decision(
            actor_id=buyer_id,
            action=action,
            allowed=False,
            policy="account",
            reason="session_invalid",
            resource_type="User",
            resource_id=buyer_id,
        )
        raise AuthorizationDenied()


def _locked_products(returned, request):
    by_id = {}
    for product in returned or ():
        if not isinstance(product, Product) or product.id in by_id:
            raise RuntimeError("Inventory helper returned an invalid product list.")
        by_id[product.id] = product
    if set(by_id) != set(request.product_ids):
        raise ValidationError("One or more products are unavailable.")
    return [by_id[product_id] for product_id in request.product_ids]  # sorted by ID


def _quote(session, ports, request, buyer_id, subtotal, now):
    if request.coupon_code is None:
        return CouponQuote(coupon_id=None, discount_cents=0)
    quote = _in_transaction(
        session,
        ports.quote_coupon,
        session,
        request.coupon_code,
        buyer_id,
        subtotal,
        lock=True,
        now=now,
    )
    coupon_id = getattr(quote, "coupon_id", None)
    discount = getattr(quote, "discount_cents", None)
    if type(discount) is not int or discount < 0:
        raise RuntimeError("Coupon helper returned an invalid discount.")
    if not isinstance(coupon_id, str):
        # Never silently charge full price when the buyer asked for a coupon.
        raise ValidationError("This coupon cannot be applied.")
    return CouponQuote(coupon_id=coupon_id, discount_cents=discount)


# ---------------------------------------------------------------- payment


def _charge(session, ports, charge_request):
    try:
        return _in_transaction(session, ports.charge_gateway, dict(charge_request))
    except PaymentVerificationError:
        raise
    except ConflictError as exc:
        # Same buyer key, different amount/card than the charge the gateway stored.
        # The gateway refused, so nothing new was charged now, but the EARLIER charge
        # under this key may exist without an order (T40). So never tell the Buyer to
        # just start over; point to My orders. Fixed text: never echo gateway text.
        raise GatewayConflict(
            "This checkout key was already used for a payment with different details. "
            "Check My orders before paying again; an earlier payment may need review."
        ) from exc
    except Exception as exc:
        raise PaymentVerificationError("Gateway call failed.") from exc


def verify_payment_binding(payment, charge_request):
    """Defence in depth on top of Nour's signature check (shared.payments.verify_result).

    Accept the result only if it is EXACTLY the signed payment shape and its amount,
    currency, buyer-scoped key and request hash equal what this server computed.
    """
    try:
        # VerifiedPayment is a TypedDict (a plain dict). Accept a dataclass too, so an
        # owner's typed result never turns every real payment into a 502.
        if dataclasses.is_dataclass(payment) and not isinstance(payment, type):
            payment = dataclasses.asdict(payment)
        if not isinstance(payment, Mapping) or set(payment) != PAYMENT_FIELDS:
            raise ValueError("payment fields")
        expected = {
            "protocol_version": 1,
            "amount_cents": charge_request["amount_cents"],
            "currency": charge_request["currency"],
            "idempotency_key": charge_request["idempotency_key"],
            "request_hash": request_hash(charge_request),
        }
        for field, value in expected.items():
            if type(payment[field]) is not type(value) or payment[field] != value:
                raise ValueError(field)
        if payment["status"] not in {"Approved", "Declined"}:
            raise ValueError("status")
        charge_id = payment["charge_id"]
        if not isinstance(charge_id, str) or str(uuid.UUID(charge_id)) != charge_id:
            raise ValueError("charge_id")
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise PaymentVerificationError("Gateway result does not match this checkout.") from exc
    return dict(payment)


# ---------------------------------------------------------------- post-approval writes


def _decrement(session, ports, products, request):
    quantities = dict(request.items)
    before = {product.id: product.stock for product in products}
    _in_transaction(session, ports.decrement_stock, session, products, request.item_dicts())
    session.flush()
    for product in products:
        session.refresh(product)
        if product.stock != before[product.id] - quantities[product.id] or product.stock < 0:
            raise RuntimeError("Stock was not decremented exactly once.")


def _redeem(session, ports, quote, buyer_id, order_id):
    coupon = session.get(Coupon, quote.coupon_id)  # Locked by quote_coupon(lock=True).
    if coupon is None:
        raise RuntimeError("Quoted coupon disappeared.")
    uses_before = coupon.uses_count
    _in_transaction(session, ports.redeem_coupon, session, quote, buyer_id, order_id)
    session.flush()
    session.refresh(coupon)
    use = session.scalar(select(CouponUse).where(CouponUse.order_id == order_id))
    if (
        use is None
        or use.coupon_id != quote.coupon_id
        or use.buyer_id != buyer_id
        or coupon.uses_count != uses_before + 1
        or coupon.uses_count > coupon.max_uses
    ):
        raise RuntimeError("Coupon was not redeemed exactly once.")


@dataclass(frozen=True)
class _Outcome:
    order: Order
    buyer_id: str
    order_id: str
    charge_id: str
    payment_status: str
    order_status: str
    amount_cents: int


def _locked_checkout(session, ports, buyer_id, request, fingerprint, attempt, now, trace):
    # The route's unlocked pre-check loaded products into the identity map. Expire
    # everything so the locked SELECTs below repopulate from current committed rows.
    session.expire_all()
    actor, sellers = _lock_buyer_and_sellers(session, buyer_id, request.items)
    products = _locked_products(
        _in_transaction(
            session, ports.load_checkout_products, session, request.item_dicts(), lock=True
        ),
        request,
    )
    if not authorize(actor, "checkout.create", {"products": products}).allowed:
        raise AuthorizationDenied()  # P3 on fresh locked rows: published, not own product.

    seller_ids = {product.seller_id for product in products}
    if len(seller_ids) != 1:
        raise ValidationError("All products in an order must come from one seller.")
    _require_active_seller(buyer_id, products, sellers)  # T42, before stock/coupon/charge.
    quantities = dict(request.items)
    if any(product.stock < quantities[product.id] for product in products):
        raise ConflictError("Insufficient stock for one or more products.")

    subtotal = subtotal_cents((product.price_cents, quantities[product.id]) for product in products)
    quote = _quote(session, ports, request, buyer_id, subtotal, now)
    discount, total = apply_discount(subtotal, quote.discount_cents)
    quote = CouponQuote(coupon_id=quote.coupon_id, discount_cents=discount)

    charge_request = {
        "test_card_label": request.test_card_label,
        "amount_cents": total,
        "currency": CURRENCY,
        "idempotency_key": gateway_idempotency_key(buyer_id, request.idempotency_key, fingerprint),
    }
    _require_valid_session(actor, buyer_id)
    trace["amount_cents"] = total
    trace["payment_attempted"] = True
    payment = verify_payment_binding(_charge(session, ports, charge_request), charge_request)
    if session.scalar(select(Payment.id).where(Payment.charge_id == payment["charge_id"])):
        raise PaymentVerificationError("Charge is already bound to another order.")
    trace["charge_id"], trace["payment_status"] = payment["charge_id"], payment["status"]

    approved = payment["status"] == "Approved"
    order = Order(
        buyer_id=buyer_id,
        seller_id=seller_ids.pop(),
        status="Paid" if approved else "Failed",
        shipping_address=request.shipping_address,
        subtotal_cents=subtotal,
        discount_cents=discount,
        total_cents=total,
        currency=CURRENCY,
        coupon_id=quote.coupon_id,  # Attempted coupon; usage is ONLY coupon_uses/uses_count.
    )
    session.add(order)
    session.flush()
    session.add_all(
        OrderItem(
            order_id=order.id,
            product_id=product.id,
            name=product.name,  # Snapshots: later product edits never rewrite history.
            quantity=quantities[product.id],
            unit_price_cents=product.price_cents,
        )
        for product in products
    )
    session.add(
        Payment(
            order_id=order.id,
            charge_id=payment["charge_id"],
            status=payment["status"],
            amount_cents=total,
            currency=CURRENCY,
        )
    )
    try:
        session.flush()  # A concurrent twin using the same charge ID loses HERE.
    except IntegrityError as exc:
        raise PaymentVerificationError("Charge is already bound to another order.") from exc
    if approved:
        _decrement(session, ports, products, request)
        if quote.coupon_id is not None:
            _redeem(session, ports, quote, buyer_id, order.id)
    attempt.order_id = order.id
    try:
        session.flush()
    except IntegrityError as exc:
        raise ConflictError("Checkout conflicted with a concurrent change. Retry.") from exc
    return _Outcome(
        order=order,
        buyer_id=buyer_id,
        order_id=order.id,
        charge_id=payment["charge_id"],
        payment_status=payment["status"],
        order_status=order.status,
        amount_cents=total,
    )


def _audit(outcome):
    """Record committed facts only. A logging failure never undoes or retries a payment."""
    try:
        payment_event(
            actor_id=outcome.buyer_id,
            order_id=outcome.order_id,
            charge_id=outcome.charge_id,
            status=outcome.payment_status,
            amount_cents=outcome.amount_cents,
            currency=CURRENCY,
        )
        order_state_change(
            actor_id=outcome.buyer_id,
            order_id=outcome.order_id,
            action="checkout.create",
            from_state=None,
            to_state=outcome.order_status,
        )
    except Exception:
        current_app.logger.error("Checkout audit event could not be written.")


def _audit_rejection(buyer_id, reason, trace):
    """A refused gateway result is a payment event too (PDF: log every payment)."""
    fields = {"actor_id": buyer_id, "action": "checkout.create", "reason": reason}
    if type(trace.get("amount_cents")) is int:
        fields.update(amount_cents=trace["amount_cents"], currency=CURRENCY)
    try:
        emit("payment_rejected", **fields)
    except Exception:
        current_app.logger.error("Checkout rejection audit event could not be written.")


def _audit_unrecorded_charge(buyer_id, trace):
    """A verified charge exists at the gateway but its order rolled back (T40).

    Records exactly which charge needs reconciliation; IDs and codes only.
    """
    try:
        emit(
            "payment_unrecorded",
            actor_id=buyer_id,
            action="checkout.create",
            reason="post_charge_rollback",
            charge_id=trace["charge_id"],
            payment_status=trace["payment_status"],
            amount_cents=trace["amount_cents"],
            currency=CURRENCY,
        )
    except Exception:
        current_app.logger.error("Unrecorded-charge audit event could not be written.")


def checkout(user, payload, *, ports=None, now=None):
    """Contract entry point. Raises ValidationError, ConflictError, AuthorizationDenied,
    PaymentVerificationError or CheckoutUnavailable; the route maps them to HTTP."""
    try:
        request = parse_checkout_request(payload)
    except ValidationError as exc:
        exc.payment_attempted = False
        raise
    ports = ports if ports is not None else resolve_ports(current_app)
    _require_ports(ports, request)
    session = db.session()  # The request's Session, adopted as-is (CONTRACTS.md).
    buyer_id = user.id
    fingerprint = request_fingerprint(request)
    trace = {}
    lease_token = None
    owns_lease = False
    attempt_id = None
    try:
        # Phase 0: bind the key to this exact request and commit that binding alone.
        existing = _find_attempt(session, buyer_id, request.idempotency_key)
        if existing is not None:
            replayed = _resolve_attempt(session, existing, buyer_id, fingerprint)
            if replayed is not None:
                return replayed
            # Same key and same request, but no order: an earlier try may already have
            # been charged. Resume it once no creator holds it (T40).
        else:
            lease_token = _reserve(session, buyer_id, request.idempotency_key, fingerprint)
        # Phase 1: one locked transaction. Lock order: attempt -> buyer -> products ->
        # coupon. A concurrent duplicate waits here, then replays, resumes or gets 409.
        replayed, owns_lease, attempt = _lock_resolved_attempt(
            session, buyer_id, request.idempotency_key, fingerprint, lease_token
        )
        if replayed is not None:
            session.rollback()  # Release the attempt lock now, not at request teardown.
            return replayed
        attempt_id = attempt.id
        # Only the lease-holding creator can prove nothing was charged under this key.
        # A resumed attempt stays "payment may have happened" whatever fails next.
        trace["payment_attempted"] = not owns_lease
        outcome = _locked_checkout(
            session,
            ports,
            buyer_id,
            request,
            fingerprint,
            attempt,
            now if now is not None else utcnow(),
            trace,
        )
        attempt.lease_token = None
        attempt.lease_expires_at = None
        session.commit()
    except BaseException as exc:
        session.rollback()
        reported = isinstance(exc, (ValidationError, AuthorizationDenied, ConflictError))
        if owns_lease:
            retired = False
            if trace.get("payment_attempted") is False and reported:
                # The handler sends payment_attempted=false only for a RETIRED attempt,
                # with the checkout_retired proof (Nour's review, November 27).
                retired = _retire(session, attempt_id, lease_token)
                if retired:
                    exc.checkout_retired = True
                else:
                    trace["payment_attempted"] = True
            if not retired:  # Taken over, failed retirement, or not retirable: release.
                _end_lease(session, attempt_id, lease_token)
        elif lease_token is not None:  # Created the row but failed before owning it.
            _release_unowned_token(session, buyer_id, request.idempotency_key, lease_token)
        if isinstance(exc, AttemptRetired):
            exc.payment_attempted = False  # Retired: nothing was or can be charged.
            exc.checkout_retired = True
        elif reported:
            # Helper/gateway failures after dispatch and reused-key conflicts
            # must preserve recovery. Missing phase information is uncertain.
            exc.payment_attempted = trace.get("payment_attempted", True)
        if "charge_id" in trace and not isinstance(exc, PaymentVerificationError):
            _audit_unrecorded_charge(buyer_id, trace)
        if isinstance(exc, PaymentVerificationError):
            _audit_rejection(buyer_id, "verification_failed", trace)
        elif isinstance(exc, GatewayConflict):
            _audit_rejection(buyer_id, "gateway_key_conflict", trace)
        raise
    _audit(outcome)
    return CheckoutResult(order=outcome.order, replayed=False)


def _authorize_retirement_actor(session, buyer_id):
    actor = session.scalar(
        select(User)
        .where(User.id == buyer_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    _require_valid_session(actor, buyer_id, action="checkout.retire")
    if not authorize(actor, "checkout.retire", {}).allowed:
        raise AuthorizationDenied()


def retire_unused_checkout(user, key):
    """Commit a missing-key tombstone, or confirm an existing retirement.

    Never infer no charge from missing orders or an expired lease. Any existing
    non-retired attempt is uncertain and cannot be closed through this operation.
    A unique-key conflict with checkout re-reads under lock before deciding.
    """
    from marketplace.services.checkout_input import IDEMPOTENCY_KEY

    if not isinstance(key, str) or not IDEMPOTENCY_KEY.fullmatch(key):
        raise ValidationError("Invalid checkout key.")
    session = db.session()
    buyer_id = user.id
    try:
        attempt = _find_attempt(session, buyer_id, key, lock=True)
        actor_locked = False
        if attempt is None:
            # Acquire SHARE before the FK insert's KEY SHARE, avoiding a lock
            # upgrade behind a concurrent Admin. No attempt row is locked yet.
            _authorize_retirement_actor(session, buyer_id)
            actor_locked = True
            attempt = CheckoutAttempt(
                buyer_id=buyer_id,
                idempotency_key=key,
                request_hash="0" * 64,
                retired_at=utcnow(),
                lease_expires_at=None,
            )
            session.add(attempt)
            try:
                session.flush()
            except IntegrityError:
                # Release the actor before waiting on the winner's attempt,
                # then use checkout's attempt -> actor order with fresh reads.
                session.rollback()
                actor_locked = False
                attempt = _find_attempt(session, buyer_id, key, lock=True)
        if not actor_locked:
            _authorize_retirement_actor(session, buyer_id)
        if attempt is None or attempt.retired_at is None or attempt.order_id is not None:
            raise ConflictError("This checkout may have been charged. Retry it or check My orders.")
        attempt_id = attempt.id
        session.commit()
    except BaseException:
        session.rollback()
        raise
    try:
        emit(
            "checkout_retired",
            actor_id=buyer_id,
            action="checkout.retire",
            resource_type="CheckoutAttempt",
            resource_id=attempt_id,
        )
    except Exception:
        current_app.logger.error("Checkout retirement audit event could not be written.")
