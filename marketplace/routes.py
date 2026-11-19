"""Working catalog + protected feature stubs. See docs/STATUS.md before claiming completion."""

from pathlib import Path
from uuid import UUID

from flask import jsonify, render_template, request, send_file
from sqlalchemy import select, text

from marketplace.models import Order, Product, User, db
from marketplace.policy import protected
from marketplace.services.errors import ValidationError
from shared.http import error

ROOT = Path(__file__).resolve().parents[1]


def product_context(product_id):
    return {"resource": db.session.get(Product, product_id)}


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
    }


# method, path, action, owner, context loader. Shared with contract generation/tests.
FEATURE_ROUTES = [
    ("GET", "/seller", "product.list_own", "Roua", None),
    ("GET", "/seller/orders", "order.list_seller", "Roua", None),
    ("GET", "/orders", "order.list_buyer", "Nour", None),
    ("GET", "/api/seller/products", "product.list_own", "Roua", None),
    ("POST", "/api/seller/products", "product.create", "Roua", None),
    ("PATCH", "/api/seller/products/<product_id>", "product.update", "Roua", product_context),
    (
        "POST",
        "/api/seller/products/<product_id>/publish",
        "product.publish",
        "Roua",
        product_context,
    ),
    ("POST", "/api/coupons/preview", "coupon.preview", "Mhamad", checkout_context),
    ("GET", "/api/buyer/orders", "order.list_buyer", "Nour", None),
    ("GET", "/api/buyer/orders/<order_id>", "order.view_buyer", "Nour", order_context),
    ("POST", "/api/buyer/orders/<order_id>/deliver", "order.deliver", "Nour", order_context),
    ("GET", "/api/seller/orders", "order.list_seller", "Roua", None),
    ("GET", "/api/seller/orders/<order_id>", "order.view_seller", "Roua", order_context),
    ("POST", "/api/seller/orders/<order_id>/ship", "order.ship", "Roua", order_context),
    ("POST", "/api/finance/coupons", "coupon.create", "Mhamad", None),
    ("GET", "/api/finance/payments", "payment.list", "Mhamad", None),
]


def register_routes(app):
    from marketplace.accounts import register_accounts
    from marketplace.checkout_routes import register_checkout

    register_checkout(app, checkout_context)
    register_accounts(app)

    @app.get("/assets/accounts.js")
    @protected("catalog.browse")
    def accounts_script():
        return send_file(Path(app.root_path) / "assets/accounts.js", mimetype="text/javascript")

    @app.get("/checkout")
    @protected("checkout.page")
    def checkout_page():
        from flask_login import current_user

        products = list(
            db.session.scalars(
                select(Product)
                .where(
                    Product.status == "Published",
                    Product.seller_id != current_user.id,
                    Product.stock > 0,
                )
                .order_by(Product.id)
                .limit(100)
            )
        )
        return render_template("checkout.html", products=products)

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
        query = select(Product).where(Product.status == "Published")
        term = request.args.get("q", "").strip()[:160]
        if term:
            query = query.where(Product.name.icontains(term, autoescape=True))
        return query.order_by(Product.id).limit(100)

    @app.get("/")
    @protected("catalog.browse")
    def home():
        products = list(db.session.scalars(published_query()))
        return render_template("catalog.html", products=products)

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
        user = db.session.scalar(select(User).where(User.email == email))
        stored = user.password_hash if user else app.config["DUMMY_PASSWORD_HASH"]
        valid = (
            len(raw_email) <= 254
            and len(email) <= 254
            and len(password) <= 128
            and check_password_hash(stored, password)
        )
        if user is None or not valid or user.suspended:
            emit("login_failed", actor_id=None, reason="invalid_credentials")
            return render_template("login.html", failure=True), 401
        start_session(user)
        emit("login_succeeded", actor_id=user.id)
        return redirect("/api/auth/me")

    for method, path, action, owner, context in FEATURE_ROUTES:

        def unfinished(owner=owner, **kwargs):
            return error(
                "not_implemented", f"Foundation stub; assigned to {owner}. See docs/STATUS.md.", 501
            )

        # Limiter identifies decorated callables by name. Give each stub its own
        # identity so preview and checkout cannot accidentally share counters.
        unfinished.__name__ = action.replace(".", "_") + (
            "_page" if not path.startswith("/api/") else ""
        )
        view = protected(action, context)(unfinished)
        if action == "coupon.preview":
            view = app.extensions["team_limiter"].limit("20 per minute")(view)
            from marketplace.auth import credential_action_key

            view = app.extensions["team_limiter"].limit(
                "20 per minute", key_func=credential_action_key, scope="coupon-preview-account"
            )(view)
        endpoint = action + (".page" if not path.startswith("/api/") else "")
        app.add_url_rule(path, endpoint=endpoint, view_func=view, methods=[method])
