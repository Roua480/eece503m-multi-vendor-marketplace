"""Seller pages reuse the existing product and shipping JSON handlers for writes."""

from pathlib import Path

from flask import render_template, request, send_file
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from marketplace.checkout_routes import order_json
from marketplace.models import Order, Product, db
from marketplace.pagination import paginate, parse_page
from marketplace.policy import authorize, protected
from marketplace.services.errors import ValidationError


def register_seller_pages(app):
    @app.get("/assets/seller.js")
    @protected("catalog.browse")
    def seller_script():
        return send_file(Path(app.root_path) / "assets/seller.js", mimetype="text/javascript")

    @app.get("/seller", endpoint="product.list_own.page")
    @protected("product.list_own")
    def products_page():
        try:
            products = list(
                db.session.scalars(
                    select(Product)
                    .where(Product.seller_id == current_user.id)
                    .order_by(Product.id)
                    .limit(100)
                )
            )
            cards = [
                {
                    "product": product,
                    "can_edit": authorize(
                        current_user, "product.update", {"resource": product}
                    ).allowed,
                    "can_publish": authorize(
                        current_user, "product.publish", {"resource": product}
                    ).allowed,
                    "can_image": authorize(
                        current_user, "product.image_update", {"resource": product}
                    ).allowed,
                }
                for product in products
            ]
            can_create = authorize(current_user, "product.create", {}).allowed
            return render_template("seller.html", cards=cards, can_create=can_create)
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.error("Seller products could not be loaded.")
            return render_template("seller.html", unavailable=True), 500

    @app.get("/seller/orders", endpoint="order.list_seller.page")
    @protected("order.list_seller")
    def seller_orders_page():
        try:
            page = parse_page(request.args)
        except ValidationError:
            return render_template("seller_orders.html", page_invalid=True), 422
        try:
            own = select(Order).where(Order.seller_id == current_user.id)  # Owner filter first.
            orders, next_after = paginate(db.session, own, Order.id, page)
            cards = [
                {
                    "order": order_json(order),
                    "can_ship": authorize(current_user, "order.ship", {"resource": order}).allowed,
                }
                for order in orders
            ]
            return render_template(
                "seller_orders.html", cards=cards, next_after=next_after, page_after=page.after
            )
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.error("Seller orders could not be loaded.")
            return render_template("seller_orders.html", unavailable=True), 500
