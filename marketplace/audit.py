"""JSON audit events on stdout. Never log credentials, tokens or request bodies."""

import json
import logging
import re
import sys
from datetime import UTC, datetime

from flask import current_app, g, has_request_context

FIELDS = {
    "actor_id",
    "action",
    "resource_type",
    "resource_id",
    "resource_ids",
    "decision",
    "policy",
    "reason",
    "from_state",
    "to_state",
    "charge_id",
    "amount_cents",
    "currency",
    "payment_status",
}

REQUIRED = {
    "authorization": {
        "actor_id",
        "action",
        "resource_type",
        "resource_id",
        "decision",
        "policy",
        "reason",
    },
    "login_succeeded": {"actor_id"},
    "login_failed": {"actor_id", "reason"},
    "admin_operation": {"actor_id", "action", "resource_type", "resource_id", "decision", "reason"},
    "payment": {
        "actor_id",
        "action",
        "resource_type",
        "resource_id",
        "charge_id",
        "payment_status",
        "amount_cents",
        "currency",
    },
    "order_state_change": {
        "actor_id",
        "action",
        "resource_type",
        "resource_id",
        "from_state",
        "to_state",
    },
}
SYMBOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:+-]{0,127}\Z", re.ASCII)
EVENT = re.compile(r"[a-z][a-z0-9_]{0,63}\Z", re.ASCII)
ACTION = re.compile(r"[a-z][a-z0-9_.]{0,127}\Z", re.ASCII)
REASON = re.compile(r"[a-z][a-z0-9_]{0,63}\Z", re.ASCII)
STATES = {"Paid", "Failed", "Shipped", "Delivered"}


def _symbol(value, *, nullable=False):
    return (value is None and nullable) or (
        isinstance(value, str) and SYMBOL.fullmatch(value) is not None
    )


def _validate(event, fields):
    # Reject raw nested payloads and free text; never include rejected values in errors.
    if not isinstance(event, str) or not EVENT.fullmatch(event):
        raise ValueError("Audit event must be a short machine-readable name")
    if set(fields) - FIELDS:
        raise ValueError("Unsupported audit fields")
    if REQUIRED.get(event, set()) - fields.keys():
        raise ValueError("Required audit fields are missing")
    for name, value in fields.items():
        if name in {"action", "reason"}:
            pattern = ACTION if name == "action" else REASON
            if not isinstance(value, str) or not pattern.fullmatch(value):
                raise ValueError("Invalid audit action or reason code")
        elif name == "resource_ids":
            if (
                not isinstance(value, list)
                or len(value) > 100
                or not all(_symbol(v) for v in value)
            ):
                raise ValueError("Invalid audit resource identifiers")
        elif name == "amount_cents":
            if type(value) is not int or not 0 <= value <= 9_000_000_000_000:
                raise ValueError("Invalid audit amount")
        elif name == "currency":
            if value != "USD":
                raise ValueError("Invalid audit currency")
        elif name == "payment_status":
            if not isinstance(value, str) or value not in {"Approved", "Declined"}:
                raise ValueError("Invalid audit payment status")
        elif name == "decision":
            if not isinstance(value, str) or value not in {"allow", "deny"}:
                raise ValueError("Invalid audit decision")
        elif name in {"from_state", "to_state"}:
            if not (name == "from_state" and value is None) and (
                not isinstance(value, str) or value not in STATES
            ):
                raise ValueError("Invalid audit order state")
        elif not _symbol(value, nullable=name in {"actor_id", "resource_type", "resource_id"}):
            raise ValueError("Audit values must be bounded identifiers or machine codes")
    if event in {
        "login_succeeded",
        "admin_operation",
        "payment",
        "order_state_change",
    } and not fields.get("actor_id"):
        raise ValueError("An actor is required for this audit event")
    if event in {"admin_operation", "payment", "order_state_change"} and not fields.get(
        "resource_id"
    ):
        raise ValueError("A resource is required for this audit event")
    if event in {"admin_operation", "payment", "order_state_change"}:
        expected_type = "User" if event == "admin_operation" else "Order"
        if fields["resource_type"] != expected_type:
            raise ValueError("Invalid audit resource type for this event")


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
    """Keep the existing interface; validate known event schemas and all field values.

    This is not a secret detector: callers must supply server-selected IDs/codes,
    never request bodies or credentials disguised as an allowed field.
    """
    _validate(event, fields)
    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "event": event,
        "request_id": getattr(g, "request_id", None) if has_request_context() else None,
        **fields,
    }
    current_app.extensions["audit_logger"].info(json.dumps(record, sort_keys=True))


def authorization_decision(
    *,
    actor_id: str | None,
    action: str,
    allowed: bool,
    policy: str,
    reason: str,
    resource_type: str | None = None,
    resource_id: str | None = None,
    resource_ids: list[str] | None = None,
) -> None:
    if type(allowed) is not bool:
        raise ValueError("Authorization outcome must be boolean")
    fields = dict(
        actor_id=actor_id,
        action=action,
        decision="allow" if allowed else "deny",
        policy=policy,
        reason=reason,
        resource_type=resource_type,
        resource_id=resource_id,
    )
    if resource_ids is not None:
        fields["resource_ids"] = resource_ids
    emit("authorization", **fields)


def login_event(
    *, actor_id: str | None, succeeded: bool, reason: str = "invalid_credentials"
) -> None:
    if type(succeeded) is not bool:
        raise ValueError("Login outcome must be boolean")
    if succeeded:
        emit("login_succeeded", actor_id=actor_id)
    else:
        emit("login_failed", actor_id=actor_id, reason=reason)


def admin_operation(
    *,
    actor_id: str,
    action: str,
    target_user_id: str,
    decision: str = "allow",
    reason: str = "completed",
) -> None:
    """Owner calls after a successful commit; policy denials are already audited."""
    if not isinstance(action, str) or action not in {
        "admin.bootstrap",
        "admin.verify_seller",
        "admin.suspend",
        "admin.reactivate",
    }:
        raise ValueError("Unknown Admin audit action")
    emit(
        "admin_operation",
        actor_id=actor_id,
        action=action,
        resource_type="User",
        resource_id=target_user_id,
        decision=decision,
        reason=reason,
    )


def payment_event(
    *,
    actor_id: str,
    order_id: str,
    charge_id: str,
    status: str,
    amount_cents: int,
    currency: str = "USD",
) -> None:
    """Record a verified, persisted payment outcome, not an untrusted gateway body."""
    emit(
        "payment",
        actor_id=actor_id,
        action="payment.record",
        resource_type="Order",
        resource_id=order_id,
        charge_id=charge_id,
        payment_status=status,
        amount_cents=amount_cents,
        currency=currency,
    )


def order_state_change(
    *, actor_id: str, order_id: str, action: str, from_state: str | None, to_state: str
) -> None:
    """Record a committed change. No DB writes, permission checks or state mutation."""
    if not isinstance(action, str) or action not in {
        "checkout.create",
        "order.ship",
        "order.deliver",
    }:
        raise ValueError("Unknown order audit action")
    emit(
        "order_state_change",
        actor_id=actor_id,
        action=action,
        resource_type="Order",
        resource_id=order_id,
        from_state=from_state,
        to_state=to_state,
    )
