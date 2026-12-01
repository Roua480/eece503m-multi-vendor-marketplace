"""Buyer order history, detail and delivery confirmation."""

from pathlib import Path

from flask import g, jsonify, render_template, request, send_file
from flask_login import current_user
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException, UnsupportedMediaType

from marketplace.audit import authorization_decision, order_state_change
from marketplace.checkout_routes import order_json
from marketplace.models import Order, User, db
from marketplace.pagination import paginate, parse_page
from marketplace.policy import authorize, protected
from marketplace.services.errors import AuthorizationDenied, ConflictError, ValidationError
from shared.http import empty_json_body, error


def _buyer_orders():
    return select(Order).where(Order.buyer_id == current_user.id)


def _order_context(order_id):
    return {"resource": db.session.scalar(_buyer_orders().where(Order.id == order_id))}


def _history(page):
    """One page of the Buyer's own orders (owner filter first, then the shared cursor)."""
    orders, next_after = paginate(db.session, _buyer_orders(), Order.id, page)
    return [order_json(order) for order in orders], next_after


def _lock_actor(session, actor_id):
    # Take the actor lock first, as in Seller shipping. FOR SHARE keeps the
    # account attributes stable through the delivery commit.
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


def register_buyer_orders(app):
    @app.get("/assets/buyer-orders.js")
    @protected("catalog.browse")
    def buyer_orders_script():
        return send_file(Path(app.root_path) / "assets/buyer-orders.js", mimetype="text/javascript")

    @app.get("/orders", endpoint="order.list_buyer.page")
    @protected("order.list_buyer")
    def orders_page():
        try:
            page = parse_page(request.args)
        except ValidationError:
            return render_template("buyer_orders.html", page_invalid=True), 422
        try:
            orders, next_after = _history(page)
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.error("Buyer order history could not be loaded.")
            return render_template("buyer_orders.html", history_unavailable=True), 500
        return render_template(
            "buyer_orders.html", orders=orders, next_after=next_after, page_after=page.after
        )

    @app.get("/api/buyer/orders", endpoint="order.list_buyer")
    @protected("order.list_buyer")
    def list_orders():
        try:
            page = parse_page(request.args)
        except ValidationError as exc:
            return error("validation_error", str(exc), 422)
        items, next_after = _history(page)
        return jsonify(items=items, next_after=next_after)

    @app.get("/api/buyer/orders/<order_id>", endpoint="order.view_buyer")
    @protected("order.view_buyer", _order_context)
    def view_order(order_id):
        return jsonify(order=order_json(g.policy_context["resource"]))

    @app.post("/api/buyer/orders/<order_id>/deliver", endpoint="order.deliver")
    @protected("order.deliver", _order_context)
    def deliver_order(order_id):
        session = db.session()
        actor_id = current_user.id
        try:
            # Flask-WTF may consume form data before the handler checks the raw body.
            if request.mimetype in {"application/x-www-form-urlencoded", "multipart/form-data"}:
                raise UnsupportedMediaType()
            if not empty_json_body():
                session.rollback()
                return error("validation_error", "Delivery does not accept any fields.", 422)
            actor = _lock_actor(session, actor_id)
            if actor is None:
                authorization_decision(
                    actor_id=actor_id,
                    action="order.deliver",
                    allowed=False,
                    policy="account",
                    reason="actor_missing",
                    resource_type="Order",
                    resource_id=order_id,
                )
                raise AuthorizationDenied()
            order = _lock_order(session, order_id)
            # Recheck signed-session validity, P1 and P4 after both lock waits.
            if not authorize(actor, "order.deliver", {"resource": order}).allowed:
                raise AuthorizationDenied()
            result = session.execute(
                update(Order)
                .where(Order.id == order.id, Order.status == "Shipped")
                .values(status="Delivered")
                .execution_options(synchronize_session="fetch")
            )
            if result.rowcount != 1:
                raise ConflictError("Order state changed. Delivery was not applied.")
            body = {"order": order_json(order)}
            session.commit()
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
            app.logger.error("Order delivery could not be persisted.")
            return error("internal_error", "An internal error occurred.", 500)
        try:
            order_state_change(
                actor_id=actor_id,
                order_id=order_id,
                action="order.deliver",
                from_state="Shipped",
                to_state="Delivered",
            )
        except Exception:
            app.logger.error("Order delivery audit event could not be written.")
        return jsonify(body)
