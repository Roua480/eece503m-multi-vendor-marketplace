"""POST /api/checkout (Abd Rahman). Business logic lives in marketplace.services.checkout.

The central guard has already run RBAC + P3 on database-loaded products before this
handler executes; the service re-checks P3 on locked rows inside its transaction.
"""

from datetime import UTC

from flask import jsonify, request
from flask_login import current_user
from sqlalchemy import select

from marketplace.auth import credential_action_key
from marketplace.models import OrderItem, db
from marketplace.policy import protected
from marketplace.services.checkout import (
    AttemptRetired,
    CheckoutUnavailable,
    checkout,
    retire_unused_checkout,
)
from marketplace.services.errors import AuthorizationDenied, ConflictError, ValidationError
from shared.http import error
from shared.payments import PaymentVerificationError

CHECKOUT_RATE_LIMIT = "10 per minute"  # Team choice in CONTRACTS.md; owned by Abd Rahman.


def _timestamp(value):
    # SQLite returns naive values for timezone-aware columns; stored values are UTC.
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def order_json(order):
    """OpenAPI `Order` schema. Reusable by the Buyer/Seller order routes."""
    items = db.session.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.product_id)
    )
    return {
        "id": order.id,
        "buyer_id": order.buyer_id,
        "seller_id": order.seller_id,
        "status": order.status,
        "shipping_address": order.shipping_address,
        "subtotal_cents": order.subtotal_cents,
        "discount_cents": order.discount_cents,
        "total_cents": order.total_cents,
        "currency": order.currency,
        "coupon_id": order.coupon_id,
        "tracking_number": order.tracking_number,
        "created_at": _timestamp(order.created_at),
        "items": [
            {
                "product_id": item.product_id,
                "name": item.name,
                "quantity": item.quantity,
                "unit_price_cents": item.unit_price_cents,
            }
            for item in items
        ],
    }


def _safe_message(exc, fallback):
    """Domain errors are safe by contract; still bound them to one short line."""
    text = " ".join(str(exc).split())[:200]
    return text or fallback


def _checkout_error_details(exc):
    details = {"payment_attempted": getattr(exc, "payment_attempted", True)}
    if getattr(exc, "checkout_retired", False) is True:
        details["checkout_retired"] = True
    return details


def register_checkout(app, checkout_context):
    limiter = app.extensions["team_limiter"]

    @app.post("/api/checkout/retire")
    @limiter.limit(CHECKOUT_RATE_LIMIT)
    @limiter.limit(CHECKOUT_RATE_LIMIT, key_func=credential_action_key, scope="checkout-retire")
    @protected("checkout.retire")
    def checkout_retire():
        data = request.get_json()
        if not isinstance(data, dict) or set(data) != {"idempotency_key"}:
            return error("validation_error", "Provide only idempotency_key.", 422)
        try:
            retire_unused_checkout(current_user._get_current_object(), data["idempotency_key"])
        except ValidationError as exc:
            return error("validation_error", _safe_message(exc, "Invalid checkout key."), 422)
        except ConflictError as exc:
            return error("conflict", _safe_message(exc, "Checkout cannot be closed."), 409)
        except AuthorizationDenied:
            return error("forbidden", "This action is not permitted.", 403)
        return jsonify(checkout_retired=True)

    @app.post("/api/checkout", endpoint="checkout.create")
    @limiter.limit(CHECKOUT_RATE_LIMIT)  # Outermost, exactly like the former stub wiring.
    @limiter.limit(CHECKOUT_RATE_LIMIT, key_func=credential_action_key, scope="checkout-account")
    @protected("checkout.create", checkout_context)
    def checkout_create():
        try:
            result = checkout(current_user._get_current_object(), request.get_json())
        except ValidationError as exc:
            return error(
                "validation_error",
                _safe_message(exc, "Invalid checkout."),
                422,
                details=_checkout_error_details(exc),
            )
        except AttemptRetired as exc:
            return error(
                "checkout_retired",
                _safe_message(exc, "Start a new checkout."),
                409,
                details={"payment_attempted": False, "checkout_retired": True},
            )
        except ConflictError as exc:
            return error(
                "conflict",
                _safe_message(exc, "Checkout conflict."),
                409,
                details=_checkout_error_details(exc),
            )
        except AuthorizationDenied as exc:
            return error(
                "forbidden",
                "This action is not permitted.",
                403,
                details=_checkout_error_details(exc),
            )
        except PaymentVerificationError:
            return error(
                "payment_verification_failed",
                "The payment result could not be verified. No order was paid.",
                502,
            )
        except CheckoutUnavailable:
            return error(
                "not_implemented",
                "Checkout is implemented; inventory, coupon or gateway services are not "
                "merged yet. See docs/STATUS.md.",
                501,
            )
        body = {"order": order_json(result.order), "replayed": result.replayed}
        return jsonify(body), 200 if result.replayed else 201
