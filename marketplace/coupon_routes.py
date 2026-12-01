"""Finance coupon/payment APIs and Buyer coupon preview (Mhamad).

Business rules live in marketplace.services.coupons. The central guard has already
run RBAC (and P3 for preview) before any handler here executes. Coupon creation
authorizes again on a freshly locked actor row inside its own transaction, because a
suspension, role removal or session revocation can commit after the guard ran.
"""

from flask import g, jsonify, request
from flask_limiter.util import get_remote_address
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from marketplace.audit import emit
from marketplace.auth import authorize_account
from marketplace.models import Payment, User, db
from marketplace.pagination import paginate, parse_page
from marketplace.policy import protected
from marketplace.services.coupons import (
    as_utc,
    create_coupon,
    parse_coupon_definition,
    parse_preview_request,
    preview_coupon,
)
from marketplace.services.errors import AuthorizationDenied, ConflictError, ValidationError
from shared.http import error
from shared.identifiers import utcnow

# Team choice in CONTRACTS.md, owned by Mhamad: per source IP AND per Buyer account, so
# rotating IP addresses does not reset one account's coupon-guessing budget.
PREVIEW_RATE_LIMIT = "20 per minute"


def _timestamp(value):
    return as_utc(value).isoformat()


def coupon_json(coupon):
    """OpenAPI `Coupon` schema."""
    return {
        "id": coupon.id,
        "code": coupon.code,
        "type": coupon.type,
        "value": coupon.value,
        "valid_from": _timestamp(coupon.valid_from),
        "valid_until": _timestamp(coupon.valid_until),
        "max_uses": coupon.max_uses,
        "uses_count": coupon.uses_count,
    }


def payment_json(payment):
    """OpenAPI `Payment` schema: amounts and IDs only, no buyer contact data (T25)."""
    return {
        "id": payment.id,
        "order_id": payment.order_id,
        "charge_id": payment.charge_id,
        "status": payment.status,
        "amount_cents": payment.amount_cents,
        "currency": payment.currency,
        "created_at": _timestamp(payment.created_at),
    }


def _message(exc, fallback):
    """Domain errors are safe by contract; still bound them to one short line."""
    return " ".join(str(exc).split())[:200] or fallback


def _buyer_key():
    return "coupon-preview-buyer:" + (current_user.get_id() or get_remote_address())


def _lock_actor(session, actor_id):
    # FOR SHARE, like checkout and the Seller writes: an Admin suspension, role change or
    # session-version bump on this row waits until the coupon commits, never interleaves.
    return session.scalar(
        select(User)
        .where(User.id == actor_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )


def register_coupons(app, checkout_context):
    limiter = app.extensions["team_limiter"]

    @app.post("/api/finance/coupons", endpoint="coupon.create")
    @protected("coupon.create")
    def coupon_create():
        session = db.session()
        actor_id = current_user.id  # Server session identity; never a client-sent creator.
        try:
            definition = parse_coupon_definition(request.get_json())
            # Final decision on the fresh locked row: suspension, Finance role, session
            # version and absolute expiry. Exactly one audited denial if it fails.
            actor = _lock_actor(session, actor_id)
            if not authorize_account(actor, "coupon.create"):
                raise AuthorizationDenied()
            coupon = create_coupon(session, definition, actor.id)
            session.commit()
        except ValidationError as exc:
            session.rollback()
            return error("validation_error", _message(exc, "Invalid coupon."), 422)
        except ConflictError as exc:
            session.rollback()
            return error("conflict", _message(exc, "Coupon conflict."), 409)
        except AuthorizationDenied:
            session.rollback()
            return error("forbidden", "This action is not permitted.", 403)
        except SQLAlchemyError:
            # Lock timeout, deadlock or commit failure: release the actor lock now and
            # answer the fixed envelope, never the database's own message.
            session.rollback()
            app.logger.error("Coupon creation could not be persisted.")
            return error("internal_error", "An internal error occurred.", 500)
        body = {"coupon": coupon_json(coupon)}
        try:  # After commit only: log what was actually created.
            emit(
                "coupon_created",
                actor_id=actor_id,
                action="coupon.create",
                resource_type="Coupon",
                resource_id=body["coupon"]["id"],
            )
        except Exception:
            app.logger.error("Coupon creation audit event could not be written.")
        return jsonify(body), 201

    @app.get("/api/finance/payments", endpoint="payment.list")
    @protected("payment.list")
    def payment_list():
        # Every payment is reachable page by page (Finance "views all payments"), while
        # one request still returns at most 100. Shared team format: see pagination.py.
        try:
            page = parse_page(request.args)
        except ValidationError as exc:
            return error("validation_error", _message(exc, "Invalid page request."), 422)
        payments, next_after = paginate(db.session, select(Payment), Payment.id, page)
        return jsonify(items=[payment_json(payment) for payment in payments], next_after=next_after)

    @app.post("/api/coupons/preview", endpoint="coupon.preview")
    @limiter.limit(PREVIEW_RATE_LIMIT)
    @limiter.limit(PREVIEW_RATE_LIMIT, key_func=_buyer_key, scope="coupon-preview-buyer")
    @protected("coupon.preview", checkout_context)
    def coupon_preview():
        try:
            items, code = parse_preview_request(request.get_json())
            preview = preview_coupon(
                db.session(),
                current_user.id,
                items,
                g.policy_context["products"],
                code,
                now=utcnow(),
            )
        except ValidationError as exc:
            return error("validation_error", _message(exc, "Invalid coupon preview."), 422)
        except ConflictError as exc:
            return error("conflict", _message(exc, "Coupon conflict."), 409)
        finally:
            db.session.rollback()  # Preview is read-only; end the read transaction now.
        return jsonify(
            subtotal_cents=preview.subtotal_cents,
            discount_cents=preview.discount_cents,
            total_cents=preview.total_cents,
            currency=preview.currency,
        )
