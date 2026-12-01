"""Marketplace application factory. Flask CLI: flask --app marketplace ..."""

import os
from datetime import timedelta
from pathlib import Path

from flask import Flask, request
from flask_limiter import ApplicationLimit, Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_wtf.csrf import CSRFError, CSRFProtect

from marketplace.models import db
from shared.http import error, install_http

ROOT = Path(__file__).resolve().parents[1]
login_manager = LoginManager()
csrf = CSRFProtect()


def install_rate_limits(app):
    from marketplace.checkout_routes import CHECKOUT_RATE_LIMIT
    from marketplace.coupon_routes import PREVIEW_RATE_LIMIT

    # Decorator limits run at view dispatch. These independent IP budgets
    # also count requests rejected by the policy or CSRF hooks.
    routes = {
        "/login": "5 per minute",
        "/api/auth/login": "5 per minute",
        "/api/auth/register/code": "5 per 15 minutes",
        "/api/checkout": CHECKOUT_RATE_LIMIT,
        "/api/checkout/retire": CHECKOUT_RATE_LIMIT,
        "/api/coupons/preview": PREVIEW_RATE_LIMIT,
    }
    app.extensions["team_limiter"] = Limiter(
        key_func=get_remote_address,
        app=app,
        default_limits=[],
        application_limits=[
            ApplicationLimit(
                limit_provider=limit,
                scope=f"before-policy:{path}",
                exempt_when=lambda path=path: request.method != "POST" or request.path != path,
            )
            for path, limit in routes.items()
        ]
        + [
            ApplicationLimit(
                limit_provider="10 per minute",
                scope="before-policy:product-images",
                exempt_when=lambda: (
                    request.endpoint not in {"product.image_upload", "product.image_delete"}
                ),
            )
        ],
    )


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        RESEND_API_KEY=os.environ.get("RESEND_API_KEY", ""),
        REQUIRE_SIGNUP_EMAIL=os.environ.get("REQUIRE_SIGNUP_EMAIL") == "true",
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
        AUTH_SESSION_MAX_AGE_SECONDS=8 * 60 * 60,
        SESSION_REFRESH_EACH_REQUEST=False,
        MAX_CONTENT_LENGTH=64 * 1024,
        WTF_CSRF_TIME_LIMIT=3600,
        AUTHORIZATION_CONFIG=str(ROOT / "config/authorization.yaml"),
        RATELIMIT_STORAGE_URI=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
        GATEWAY_URL=os.environ.get("GATEWAY_URL", "http://gateway:5001"),
        GATEWAY_API_TOKEN=os.environ.get("GATEWAY_API_TOKEN"),
        PAYMENT_SIGNING_KEY=os.environ.get("PAYMENT_SIGNING_KEY"),
    )
    if config:
        app.config.update(config)
    if app.config["REQUIRE_SIGNUP_EMAIL"] and not app.config["RESEND_API_KEY"]:
        raise RuntimeError("RESEND_API_KEY is required for email-verified signup")
    for name in ("SECRET_KEY", "SQLALCHEMY_DATABASE_URI"):
        if not app.config.get(name):
            raise RuntimeError(f"Required configuration missing: {name}")
    if len(app.config["SECRET_KEY"]) < 32:
        raise RuntimeError("SECRET_KEY must contain at least 32 characters")
    secrets = [
        app.config[name]
        for name in ("SECRET_KEY", "GATEWAY_API_TOKEN", "PAYMENT_SIGNING_KEY")
        if app.config.get(name)
    ]
    if len(set(secrets)) != len(secrets):
        raise RuntimeError(
            "Session, gateway authentication and payment signing secrets must be distinct"
        )
    age = app.config["AUTH_SESSION_MAX_AGE_SECONDS"]
    if type(age) is not int or not 1 <= age <= 8 * 60 * 60:
        raise RuntimeError("AUTH_SESSION_MAX_AGE_SECONDS must be an integer from 1 to 28800")
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(seconds=age)
    from marketplace.phone import configure_phone

    configure_phone(app)
    db.init_app(app)
    login_manager.init_app(app)
    install_http(app)

    @app.before_request
    def image_upload_body_limit():
        # Only raw raster uploads receive a larger cap; every existing JSON and
        # browser form route retains the global 64 KiB limit, including DELETE.
        if request.endpoint == "product.image_upload":
            from marketplace.product_images import MAX_UPLOAD_BYTES

            request.max_content_length = MAX_UPLOAD_BYTES

    from marketplace.audit import configure_audit
    from marketplace.auth import load_user, register_auth
    from marketplace.policy import install_policy
    from marketplace.routes import register_routes
    from marketplace.seed import register_seed

    configure_audit(app)
    login_manager.user_loader(load_user)
    install_rate_limits(app)
    # Register authorization before CSRF so even CSRF-rejected requests are authorized/logged.
    install_policy(app)
    csrf.init_app(app)
    app.register_error_handler(
        CSRFError, lambda exc: error("csrf_failed", "A valid CSRF token is required.", 400)
    )
    from marketplace.phone import register_phone

    register_auth(app)
    register_phone(app)
    register_routes(app)
    register_seed(app)
    return app
