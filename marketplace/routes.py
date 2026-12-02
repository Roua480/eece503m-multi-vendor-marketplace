"""Catalog, search and product pages, and protected stubs for unassigned routes."""

from pathlib import Path
from uuid import UUID

from flask import abort, jsonify, render_template, request, send_file, url_for
from sqlalchemy import select, text

from marketplace.models import Order, Product, User, db
from marketplace.pagination import paginate, parse_page
from marketplace.policy import protected
from marketplace.services.errors import ValidationError
from shared.http import error, valid_unicode_text

ROOT = Path(__file__).resolve().parents[1]


def requested_product_id():
    """Only a canonical product UUID may carry through sign-in."""
    value = request.args.get("product", "")
    try:
        return value if len(value) == 36 and str(UUID(value)) == value else None
    except ValueError:
        return None


def product_context(product_id):
    from flask_login import current_user

    product = db.session.get(Product, product_id)
    if product is not None:
        # Query the column, not an identity-map User that may predate suspension.
        suspended = db.session.scalar(select(User.suspended).where(User.id == product.seller_id))
        owner = current_user.is_authenticated and current_user.id == product.seller_id
        admin = current_user.is_authenticated and "Admin" in current_user.roles
        if suspended is not False and not (owner or admin):
            product = None
    return {"resource": product}


def public_products_query():
    # Visibility only: suspension never rewrites Draft/Published state (T42).
    return (
        select(Product)
        .join(User, User.id == Product.seller_id)
        .where(Product.status == "Published", User.suspended.is_(False))
    )


def order_context(order_id):
    return {"resource": db.session.get(Order, order_id)}


def checkout_context():
    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValidationError("Provide an items array.")
    if not 1 <= len(data["items"]) <= 100:
        raise ValidationError("Provide between 1 and 100 items.")
    ids = []
    for item in data["items"]:
        if not isinstance(item, dict) or set(item) != {"product_id", "quantity"}:
            raise ValidationError("Each item must contain product_id and quantity only.")
        product_id = item["product_id"]
        try:
            valid_id = isinstance(product_id, str) and str(UUID(product_id)) == product_id
        except ValueError:
            valid_id = False
        if not valid_id:
            raise ValidationError("Product IDs must be lowercase UUID strings.")
        if type(item["quantity"]) is not int or not 1 <= item["quantity"] <= 1_000_000:
            raise ValidationError("Quantities must be positive integers within the limit.")
        ids.append(product_id)
    if len(set(ids)) != len(ids):
        raise ValidationError("Duplicate product IDs are not allowed.")
    products = list(db.session.scalars(select(Product).where(Product.id.in_(ids))))
    if len(products) != len(ids):
        raise ValidationError("One or more products are unavailable.")
    return {"products": products}


def user_context(user_id):
    return {"resource": db.session.get(User, user_id)}


def product_json(product):
    return {
        "id": product.id,
        "seller_id": product.seller_id,
        "name": product.name,
        "description": product.description,
        "price_cents": product.price_cents,
        "stock": product.stock,
        "status": product.status,
        "currency": "USD",
        "image_url": url_for("product.image", product_id=product.id) if product.image else None,
    }


# method, path, action, owner, context loader. Shared with contract generation/tests.
FEATURE_ROUTES = []


def register_routes(app):
    from marketplace.accounts import register_accounts
    from marketplace.buyer_order_routes import register_buyer_orders
    from marketplace.checkout_routes import register_checkout
    from marketplace.coupon_routes import register_coupons
    from marketplace.product_images import register_product_images
    from marketplace.product_routes import _product_context, register_products
    from marketplace.seller_order_routes import register_seller_orders
    from marketplace.seller_pages import register_seller_pages

    register_checkout(app, checkout_context)
    register_accounts(app)
    register_coupons(app, checkout_context)
    register_products(app, product_json)
    register_product_images(app, product_json, product_context, _product_context)
    register_seller_orders(app, order_context)
    register_buyer_orders(app)
    register_seller_pages(app)

    @app.get("/assets/accounts.js")
    @protected("catalog.browse")
    def accounts_script():
        return send_file(Path(app.root_path) / "assets/accounts.js", mimetype="text/javascript")

    @app.get("/account")
    @protected("account.page")
    def account_page():
        return render_template("account.html")

    @app.get("/checkout")
    @protected("checkout.page")
    def checkout_page():
        from flask_login import current_user

        product_id = requested_product_id()
        query = public_products_query().where(
            Product.seller_id != current_user.id, Product.stock > 0
        )
        if product_id:
            query = query.order_by((Product.id == product_id).desc())
        products = list(db.session.scalars(query.order_by(Product.id).limit(100)))
        selected_id = product_id if any(item.id == product_id for item in products) else None
        return render_template(
            "checkout.html",
            products=products,
            selected_id=selected_id,
            product_unavailable="product" in request.args and selected_id is None,
        )

    @app.get("/healthz")
    @protected("system.health")
    def health():
        try:
            db.session.execute(text("SELECT 1"))
        except Exception:
            db.session.rollback()
            return error("not_ready", "Database is unavailable.", 503)
        return jsonify(status="ok", service="marketplace")

    def published_query():
        query = public_products_query()
        term = request.args.get("q", "").strip()[:160]
        if term:
            query = query.where(Product.name.icontains(term, autoescape=True))
        return query.order_by(Product.id).limit(100)

    @app.get("/")
    @protected("catalog.browse")
    def home():
        seller_id = request.args.get("seller")
        storefront = None
        next_after = None
        if seller_id is None:
            products = list(db.session.scalars(published_query()))
        else:
            try:
                page = parse_page(request.args)
            except ValidationError as exc:
                return error("validation_error", str(exc), 422)
            products, next_after = paginate(
                db.session,
                public_products_query().where(Product.seller_id == seller_id),
                Product.id,
                page,
            )
            storefront = db.session.execute(
                select(User.id, User.store_name).where(
                    User.id == seller_id,
                    User.is_seller.is_(True),
                    User.seller_verified.is_(True),
                    User.suspended.is_(False),
                )
            ).one_or_none()
            if storefront is None:
                abort(404)
        seller_names = dict(
            db.session.execute(
                select(User.id, User.store_name).where(
                    User.id.in_({product.seller_id for product in products}),
                    User.suspended.is_(False),
                )
            ).all()
        )
        return render_template(
            "catalog.html",
            products=products,
            seller_names=seller_names,
            storefront=storefront,
            next_after=next_after,
        )

    @app.get("/assets/site.css")
    @protected("catalog.browse")
    def stylesheet():
        return send_file(Path(app.root_path) / "assets/site.css", mimetype="text/css")

    @app.get("/api/products")
    @protected("catalog.browse")
    def products():
        return jsonify(items=[product_json(p) for p in db.session.scalars(published_query())])

    @app.get("/api/products/<product_id>")
    @protected("product.view", product_context)
    def product(product_id):
        from flask import g

        return jsonify(product=product_json(g.policy_context["resource"]))

    @app.get("/api/openapi.yaml")
    @protected("docs.view")
    def specification():
        return send_file(ROOT / "docs/openapi.yaml", mimetype="application/yaml")

    @app.get("/api/docs")
    @protected("docs.view")
    def docs():
        return render_template("docs.html")

    @app.get("/login")
    @protected("auth.login")
    def login_page():
        return render_template("login.html")

    @app.post("/login")
    @protected("auth.login")
    @app.extensions["team_limiter"].limit("5 per minute", scope="html-login")
    @app.extensions["login_account_limit"]
    def login_form():
        from flask import redirect
        from werkzeug.security import check_password_hash

        from marketplace.audit import emit
        from marketplace.auth import start_session

        if not {"email", "password"} <= set(request.form) or set(request.form) - {
            "email",
            "password",
            "csrf_token",
        }:
            return error("validation_error", "Provide email and password only.", 422)
        raw_email = request.form.get("email", "")
        email = raw_email.strip().lower()
        password = request.form.get("password", "")
        if not valid_unicode_text(email) or not valid_unicode_text(password):
            return error("validation_error", "Invalid login input.", 422)
        user = db.session.scalar(select(User).where(User.email == email))
        stored = user.password_hash if user else app.config["DUMMY_PASSWORD_HASH"]
        valid = (
            len(raw_email) <= 254
            and len(email) <= 254
            and len(password) <= 128
            and valid_unicode_text(email)
            and valid_unicode_text(password)
            and check_password_hash(stored, password)
        )
        if user is None or not valid or user.suspended:
            emit("login_failed", actor_id=None, reason="invalid_credentials")
            return render_template("login.html", failure=True), 401
        start_session(user)
        emit("login_succeeded", actor_id=user.id)
        # Normal browser logins land on the storefront. Bootstrap-restricted
        # Admins retain the permitted profile endpoint until credentials change.
        if user.must_reset_credentials:
            return redirect("/api/auth/me")
        product_id = requested_product_id()
        if user.is_buyer and product_id:
            return redirect(url_for("checkout_page", product=product_id))
        return redirect(url_for("home"))

    for method, path, action, owner, context in FEATURE_ROUTES:

        def unfinished(owner=owner, **kwargs):
            return error("not_implemented", f"Foundation stub; assigned to {owner}.", 501)

        # Limiter identifies decorated callables by name. Give each stub its own
        # identity so preview and checkout cannot accidentally share counters.
        unfinished.__name__ = action.replace(".", "_") + (
            "_page" if not path.startswith("/api/") else ""
        )
        view = protected(action, context)(unfinished)
        endpoint = action + (".page" if not path.startswith("/api/") else "")
        app.add_url_rule(path, endpoint=endpoint, view_func=view, methods=[method])
