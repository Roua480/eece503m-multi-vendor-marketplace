"""Payment gateway simulator with its own database."""

import hmac
import os

from flask import Flask, jsonify, request
from sqlalchemy import select, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import SQLAlchemyError

from gateway.models import Charge, db
from shared.http import error, install_http
from shared.payments import parse_payment_json, request_hash, signed_result


def _persist_charge(payload, fingerprint):
    insert = sqlite.insert if db.engine.dialect.name == "sqlite" else postgresql.insert
    statement = (
        insert(Charge)
        .values(
            idempotency_key=payload["idempotency_key"],
            request_hash=fingerprint,
            status="Approved" if payload["test_card_label"] == "TEST-APPROVE" else "Declined",
            amount_cents=payload["amount_cents"],
            currency=payload["currency"],
        )
        .on_conflict_do_nothing(index_elements=[Charge.idempotency_key])
        .returning(Charge)
    )
    charge = db.session.scalar(statement)
    if charge is not None:
        payment = _payment(charge)
        db.session.commit()
        return payment

    # The unique key makes competing inserts wait for the winning transaction.
    # Under PostgreSQL READ COMMITTED the following statement sees that winner.
    existing = db.session.scalars(
        select(Charge).where(Charge.idempotency_key == payload["idempotency_key"])
    ).one()
    if existing.request_hash != fingerprint:
        return None
    return _payment(existing)


def _payment(charge):
    return {
        "protocol_version": 1,
        "charge_id": charge.id,
        "status": charge.status,
        "amount_cents": charge.amount_cents,
        "currency": charge.currency,
        "idempotency_key": charge.idempotency_key,
        "request_hash": charge.request_hash,
    }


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
        if not request.is_json:
            return error("unsupported_media_type", "Send application/json.", 415)
        raw = request.get_data()
        limit = request.max_content_length
        if not request.content_length and limit is not None and len(raw) >= limit:
            return error("request_too_large", "Request exceeds the size limit.", 413)
        try:
            payload = parse_payment_json(raw)
        except (ValueError, RecursionError):
            return error("bad_request", "The request could not be processed.", 400)
        try:
            fingerprint = request_hash(payload)
        except ValueError:
            return error("validation_error", "Invalid charge request.", 422)
        try:
            payment = _persist_charge(payload, fingerprint)
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.error("Gateway charge could not be persisted.")
            return error("internal_error", "An internal error occurred.", 500)
        if payment is None:
            return error("conflict", "Charge key was already used for another request.", 409)
        return jsonify(signed_result(payment, app.config["PAYMENT_SIGNING_KEY"]))

    return app
