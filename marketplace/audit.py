"""JSON audit events on stdout. Never log credentials, tokens or request bodies."""

import json
import logging
import sys
from datetime import UTC, datetime

from flask import current_app, g, has_request_context

FIELDS = {
    "actor_id",
    "action",
    "resource_type",
    "resource_id",
    "decision",
    "policy",
    "reason",
    "from_state",
    "to_state",
    "charge_id",
    "amount_cents",
    "currency",
}


def configure_audit(app):
    logger = logging.getLogger("marketplace.audit")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    app.extensions["audit_logger"] = logger


def emit(event, **fields):
    unknown = set(fields) - FIELDS
    if unknown:
        raise ValueError(f"Unsupported audit fields: {sorted(unknown)}")
    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "event": event,
        "request_id": getattr(g, "request_id", None) if has_request_context() else None,
        **fields,
    }
    current_app.extensions["audit_logger"].info(json.dumps(record, sort_keys=True))
