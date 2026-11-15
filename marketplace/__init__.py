"""Marketplace application factory. Flask CLI: flask --app marketplace ..."""

import os
from pathlib import Path

from flask import Flask
from flask_login import LoginManager
from flask_wtf.csrf import CSRFError, CSRFProtect

from marketplace.models import db
from shared.http import error, install_http

ROOT = Path(__file__).resolve().parents[1]
login_manager = LoginManager()
csrf = CSRFProtect()


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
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
    for name in ("SECRET_KEY", "SQLALCHEMY_DATABASE_URI"):
        if not app.config.get(name):
            raise RuntimeError(f"Required configuration missing: {name}")
    if len(app.config["SECRET_KEY"]) < 32:
        raise RuntimeError("SECRET_KEY must contain at least 32 characters")
    db.init_app(app)
    login_manager.init_app(app)
    install_http(app)

    from marketplace.audit import configure_audit
    from marketplace.auth import load_user, register_auth
    from marketplace.policy import install_policy
    from marketplace.routes import register_routes
    from marketplace.seed import register_seed

    configure_audit(app)
    login_manager.user_loader(load_user)
    # Register authorization before CSRF so even CSRF-rejected requests are authorized/logged.
    install_policy(app)
    csrf.init_app(app)
    app.register_error_handler(
        CSRFError, lambda exc: error("csrf_failed", "A valid CSRF token is required.", 400)
    )
    register_auth(app)
    register_routes(app)
    register_seed(app)
    return app
