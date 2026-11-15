"""Nour's separate service foundation. The charge feature is intentionally a stub."""

import hmac
import os

from flask import Flask, jsonify, request
from sqlalchemy import text

from gateway.models import db
from shared.http import error, install_http


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(
        SQLALCHEMY_DATABASE_URI=os.environ.get("GATEWAY_DATABASE_URL"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        GATEWAY_API_TOKEN=os.environ.get("GATEWAY_API_TOKEN"),
        PAYMENT_SIGNING_KEY=os.environ.get("PAYMENT_SIGNING_KEY"),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if config:
        app.config.update(config)
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        raise RuntimeError("GATEWAY_DATABASE_URL is required")
    for name in ("GATEWAY_API_TOKEN", "PAYMENT_SIGNING_KEY"):
        if not isinstance(app.config.get(name), str) or len(app.config[name]) < 32:
            raise RuntimeError(f"{name} must contain at least 32 characters")
    if app.config["GATEWAY_API_TOKEN"] == app.config["PAYMENT_SIGNING_KEY"]:
        raise RuntimeError("Gateway authentication and response signing keys must differ")
    db.init_app(app)
    install_http(app)

    @app.get("/healthz")
    def health():
        try:
            db.session.execute(text("SELECT 1"))
        except Exception:
            db.session.rollback()
            return error("not_ready", "Database is unavailable.", 503)
        return jsonify(status="ok", service="gateway")

    @app.post("/api/charges")
    def charge():
        supplied = request.headers.get("Authorization", "")
        expected = f"Bearer {app.config['GATEWAY_API_TOKEN']}"
        if not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
            return error("unauthorized", "Service authentication required.", 401)
        return error("not_implemented", "Gateway charge implementation is assigned to Nour.", 501)

    return app
