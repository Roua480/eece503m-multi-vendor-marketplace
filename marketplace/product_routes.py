"""Seller product JSON APIs (Roua); the outer handler owns each write transaction."""

from flask import abort, jsonify, request
from flask import session as browser_session
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException

from marketplace.audit import authorization_decision, emit
from marketplace.models import Product, User, db
from marketplace.policy import authorize, protected
from marketplace.services.errors import AuthorizationDenied, ValidationError
from shared.http import error

EDITABLE = frozenset({"name", "description", "price_cents", "stock"})


def _parse_product(data, *, partial):
    if not isinstance(data, dict) or not data or set(data) - EDITABLE:
        raise ValidationError("Provide a product object containing only editable fields.")
    if not partial and set(data) != EDITABLE:
        raise ValidationError("Provide name, description, price_cents and stock.")
    values = {}
    for field, value in data.items():
        if field in {"name", "description"}:
            maximum = 160 if field == "name" else 5000
            if not isinstance(value, str) or len(value) > maximum:
                raise ValidationError(f"{field} must be text of at most {maximum} characters.")
            value = value.strip()
            # PostgreSQL text cannot contain NUL or unpaired Unicode surrogates.
            if (
                (field == "name" and not value)
                or "\x00" in value
                or any(0xD800 <= ord(character) <= 0xDFFF for character in value)
            ):
                raise ValidationError(f"{field} contains invalid text.")
        else:
            maximum = 9_000_000_000_000 if field == "price_cents" else 1_000_000
            if type(value) is not int or not 0 <= value <= maximum:
                raise ValidationError(f"{field} must be an integer between 0 and {maximum}.")
        values[field] = value
    return values


def _product_context(product_id):
    resource = db.session.get(Product, product_id)
    if resource is None:
        abort(404)
    return {"resource": resource}


def _lock_actor(session, actor_id):
    # Same user -> product lock order as checkout. FOR SHARE blocks concurrent
    # role/verification/suspension changes until this transaction is complete.
    return session.scalar(
        select(User)
        .where(User.id == actor_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )


def register_products(app, product_json):
    @app.get("/api/seller/products", endpoint="product.list_own")
    @protected("product.list_own")
    def list_products():
        query = (
            select(Product)
            .where(Product.seller_id == current_user.id)
            .order_by(Product.id)
            .limit(100)
        )
        return jsonify(items=[product_json(product) for product in db.session.scalars(query)])

    def mutate(action, *, product_id=None):
        session = db.session()
        actor_id = current_user.id
        expected_version = browser_session.get("session_version")
        try:
            if action == "product.publish":
                if request.get_data():
                    raise ValidationError("Publishing does not accept a request body.")
                values = {}
            else:
                values = _parse_product(request.get_json(), partial=action == "product.update")
            actor = _lock_actor(session, actor_id)
            if actor is None or actor.session_version != expected_version:
                authorization_decision(
                    actor_id=actor_id,
                    action=action,
                    allowed=False,
                    policy="account",
                    reason="actor_missing" if actor is None else "session_revoked",
                    resource_type="Product",
                    resource_id=product_id,
                )
                raise AuthorizationDenied()
            product = None
            if product_id is not None:
                product = session.scalar(
                    select(Product)
                    .where(Product.id == product_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                if product is None:
                    abort(404)
            context = {"resource": product} if product is not None else {}
            if not authorize(actor, action, context).allowed:
                raise AuthorizationDenied()
            if action == "product.create":
                product = Product(seller_id=actor.id, status="Draft", **values)
                session.add(product)
                changed = True
            elif action == "product.update":
                changed = any(getattr(product, field) != value for field, value in values.items())
                for field, value in values.items():
                    setattr(product, field, value)
            else:
                changed = product.status != "Published"
                product.status = "Published"
            session.flush()
            body = {"product": product_json(product)}  # Snapshot before releasing locks.
            session.commit()
        except ValidationError as exc:
            session.rollback()
            return error("validation_error", str(exc), 422)
        except AuthorizationDenied:
            session.rollback()
            return error("forbidden", "This action is not permitted.", 403)
        except HTTPException:
            session.rollback()
            raise
        except SQLAlchemyError:
            session.rollback()
            app.logger.error("Product operation could not be persisted.")
            return error("internal_error", "An internal error occurred.", 500)
        if changed:
            try:
                emit(
                    {
                        "product.create": "product_created",
                        "product.update": "product_updated",
                        "product.publish": "product_published",
                    }[action],
                    actor_id=actor_id,
                    action=action,
                    resource_type="Product",
                    resource_id=body["product"]["id"],
                )
            except Exception:
                app.logger.error("Product operation audit event could not be written.")
        return jsonify(body), 201 if action == "product.create" else 200

    @app.post("/api/seller/products", endpoint="product.create")
    @protected("product.create")
    def create_product():
        return mutate("product.create")

    @app.patch("/api/seller/products/<product_id>", endpoint="product.update")
    @protected("product.update", _product_context)
    def update_product(product_id):
        return mutate("product.update", product_id=product_id)

    @app.post("/api/seller/products/<product_id>/publish", endpoint="product.publish")
    @protected("product.publish", _product_context)
    def publish_product(product_id):
        return mutate("product.publish", product_id=product_id)
