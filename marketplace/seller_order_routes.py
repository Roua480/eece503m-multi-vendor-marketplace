"""Seller order JSON APIs (Roua). Buyer delivery and Seller pages remain separately owned."""

from flask import g, jsonify, request
from flask import session as browser_session
from flask_login import current_user
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException

from marketplace.audit import authorization_decision, order_state_change
from marketplace.checkout_routes import order_json
from marketplace.models import Order, User, db
from marketplace.pagination import paginate, parse_page
from marketplace.policy import authorize, protected
from marketplace.services.errors import AuthorizationDenied, ConflictError, ValidationError
from shared.http import error


def _tracking_number(data):
    if not isinstance(data, dict) or set(data) != {"tracking_number"}:
        raise ValidationError("Provide tracking_number only.")
    value = data["tracking_number"]
    if not isinstance(value, str) or not 1 <= len(value) <= 120:
        raise ValidationError("tracking_number must be text of 1 to 120 characters.")
    value = value.strip()
    if (
        not value
        or "\x00" in value
        or any(0xD800 <= ord(character) <= 0xDFFF for character in value)
    ):
        raise ValidationError("tracking_number must contain valid, nonblank text.")
    return value


def _lock_actor(session, actor_id):
    # User before resource, matching product mutations and checkout. FOR SHARE
    # excludes concurrent session/role/suspension updates through commit.
    return session.scalar(
        select(User)
        .where(User.id == actor_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )


def _lock_order(session, order_id):
    return session.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def register_seller_orders(app, order_context):
    @app.get("/api/seller/orders", endpoint="order.list_seller")
    @protected("order.list_seller")
    def list_orders():
        try:
            page = parse_page(request.args)
        except ValidationError as exc:
            return error("validation_error", str(exc), 422)
        own = select(Order).where(Order.seller_id == current_user.id)  # Owner filter first.
        orders, next_after = paginate(db.session, own, Order.id, page)
        return jsonify(items=[order_json(order) for order in orders], next_after=next_after)

    @app.get("/api/seller/orders/<order_id>", endpoint="order.view_seller")
    @protected("order.view_seller", order_context)
    def view_order(order_id):
        return jsonify(order=order_json(g.policy_context["resource"]))

    @app.post("/api/seller/orders/<order_id>/ship", endpoint="order.ship")
    @protected("order.ship", order_context)
    def ship_order(order_id):
        session = db.session()
        actor_id = current_user.id
        expected_version = browser_session.get("session_version")
        try:
            tracking = _tracking_number(request.get_json())
            actor = _lock_actor(session, actor_id)
            if actor is None or actor.session_version != expected_version:
                authorization_decision(
                    actor_id=actor_id,
                    action="order.ship",
                    allowed=False,
                    policy="account",
                    reason="actor_missing" if actor is None else "session_revoked",
                    resource_type="Order",
                    resource_id=order_id,
                )
                raise AuthorizationDenied()
            order = _lock_order(session, order_id)
            if not authorize(actor, "order.ship", {"resource": order}).allowed:
                raise AuthorizationDenied()
            # P1/P4 decide permission above. This conditional write also enforces
            # the persisted transition, so a repeat can never replace tracking.
            result = session.execute(
                update(Order)
                .where(Order.id == order.id, Order.status == "Paid")
                .values(status="Shipped", tracking_number=tracking)
                .execution_options(synchronize_session="fetch")
            )
            if result.rowcount != 1:
                raise ConflictError("Order state changed. Shipping was not applied.")
            session.flush()
            body = {"order": order_json(order)}  # Snapshot before releasing the lock.
            session.commit()
        except ValidationError as exc:
            session.rollback()
            return error("validation_error", str(exc), 422)
        except AuthorizationDenied:
            session.rollback()
            return error("forbidden", "This action is not permitted.", 403)
        except ConflictError as exc:
            session.rollback()
            return error("conflict", str(exc), 409)
        except HTTPException:
            session.rollback()
            raise
        except SQLAlchemyError:
            session.rollback()
            app.logger.error("Order shipping could not be persisted.")
            return error("internal_error", "An internal error occurred.", 500)
        try:
            order_state_change(
                actor_id=actor_id,
                order_id=order_id,
                action="order.ship",
                from_state="Paid",
                to_state="Shipped",
            )
        except Exception:
            app.logger.error("Order shipping audit event could not be written.")
        return jsonify(body)
