"""Audit shape and secret-safe boundaries without database or feature writes."""

import json
from datetime import UTC, datetime

import pytest
from flask import Flask, g

from marketplace.audit import (
    admin_operation,
    authorization_decision,
    configure_audit,
    emit,
    login_event,
    order_state_change,
    payment_event,
)


@pytest.fixture
def audit():
    app = Flask("audit-tests")
    configure_audit(app)
    records = []

    class Logger:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Logger()
    with app.test_request_context():
        g.request_id = "server-generated-request-id"
        yield records


def test_authorization_schema_has_decider_and_request_correlation(audit):
    authorization_decision(
        actor_id="buyer-1",
        action="order.deliver",
        allowed=False,
        policy="P4",
        reason="policy_denied",
        resource_type="Order",
        resource_id="order-1",
    )
    row = audit[0]
    assert row == {
        "timestamp": row["timestamp"],
        "event": "authorization",
        "request_id": "server-generated-request-id",
        "actor_id": "buyer-1",
        "action": "order.deliver",
        "decision": "deny",
        "policy": "P4",
        "reason": "policy_denied",
        "resource_type": "Order",
        "resource_id": "order-1",
    }
    assert datetime.fromisoformat(row["timestamp"]).utcoffset() == UTC.utcoffset(None)


def test_legacy_emit_calls_remain_compatible_and_login_helpers_match(audit):
    emit("login_succeeded", actor_id="buyer-1")
    emit("login_failed", actor_id=None, reason="invalid_credentials")
    login_event(actor_id="buyer-1", succeeded=True)
    login_event(actor_id=None, succeeded=False)
    assert [r["event"] for r in audit] == ["login_succeeded", "login_failed"] * 2


def test_anonymous_authorization_and_multi_product_context(audit):
    authorization_decision(
        actor_id=None, action="catalog.browse", allowed=True, policy="RBAC", reason="permitted"
    )
    authorization_decision(
        actor_id="buyer-1",
        action="checkout.create",
        allowed=False,
        policy="P3",
        reason="policy_denied",
        resource_type="Product",
        resource_ids=["product-1", "product-2"],
    )
    assert audit[0]["actor_id"] is None and audit[0]["resource_id"] is None
    assert audit[1]["resource_ids"] == ["product-1", "product-2"]


@pytest.mark.parametrize(
    "action", ["admin.bootstrap", "admin.verify_seller", "admin.suspend", "admin.reactivate"]
)
def test_admin_helper_records_actor_target_and_outcome(audit, action):
    admin_operation(actor_id="admin-1", action=action, target_user_id="user-2")
    assert audit[0]["event"] == "admin_operation"
    assert audit[0]["resource_type"] == "User" and audit[0]["resource_id"] == "user-2"
    assert audit[0]["action"] == action and audit[0]["decision"] == "allow"


@pytest.mark.parametrize("status", ["Approved", "Declined"])
def test_payment_helper_records_only_verified_summary(audit, status):
    payment_event(
        actor_id="buyer-1",
        order_id="order-1",
        charge_id="charge-1",
        status=status,
        amount_cents=3500,
    )
    assert audit[0]["payment_status"] == status and audit[0]["amount_cents"] == 3500
    assert audit[0]["currency"] == "USD" and audit[0]["resource_id"] == "order-1"
    assert (
        not {"test_card_label", "signature", "shipping_address", "request_body"} & audit[0].keys()
    )


@pytest.mark.parametrize(
    "action,before,after",
    [
        ("checkout.create", None, "Paid"),
        ("checkout.create", None, "Failed"),
        ("order.ship", "Paid", "Shipped"),
        ("order.deliver", "Shipped", "Delivered"),
    ],
)
def test_committed_state_summary_supports_entire_workflow(audit, action, before, after):
    order_state_change(
        actor_id="user-1", order_id="order-1", action=action, from_state=before, to_state=after
    )
    assert audit[0]["from_state"] == before and audit[0]["to_state"] == after
    assert audit[0]["event"] == "order_state_change"


@pytest.mark.parametrize(
    "event,fields",
    [
        ("authorization", {"actor_id": "user-1"}),
        ("login_succeeded", {"actor_id": None}),
        ("login_failed", {"actor_id": None}),
        ("payment", {"actor_id": "buyer-1"}),
        ("order_state_change", {"actor_id": "buyer-1"}),
        ("admin_operation", {"actor_id": "admin-1"}),
    ],
)
def test_incomplete_known_events_are_rejected_before_logging(audit, event, fields):
    with pytest.raises(ValueError):
        emit(event, **fields)
    assert audit == []


@pytest.mark.parametrize(
    "fields",
    [
        {"password": "PRIVATE-PASSWORD"},
        {"token": "PRIVATE-TOKEN"},
        {"reason": {"password": "PRIVATE-PASSWORD"}},
        {"actor_id": ["PRIVATE-PASSWORD"]},
        {"reason": "PRIVATE PASSWORD\nFORGED LOG"},
        {"reason": "x" * 200},
        {"resource_ids": [{"secret": "PRIVATE-PASSWORD"}]},
        {"resource_ids": ["id"] * 101},
        {"resource_id": "street address with spaces"},
        {"amount_cents": True},
        {"amount_cents": 1.5},
        {"amount_cents": -1},
        {"currency": "EUR"},
        {"decision": "approved"},
        {"payment_status": "Paid"},
        {"to_state": "Pending"},
    ],
)
def test_sensitive_payload_shapes_and_invalid_values_never_reach_sink(audit, fields):
    with pytest.raises(ValueError) as failure:
        emit("test_event", **fields)
    assert not audit
    assert "PRIVATE" not in str(failure.value)


@pytest.mark.parametrize("event", ["forged\nrecord", "has spaces", "x" * 65, {}, None])
def test_invalid_event_names_are_rejected(audit, event):
    with pytest.raises(ValueError):
        emit(event, actor_id="buyer-1")
    assert audit == []


@pytest.mark.parametrize(
    "helper,kwargs",
    [
        (
            authorization_decision,
            dict(
                actor_id=None, action="catalog.browse", allowed=1, policy="RBAC", reason="permitted"
            ),
        ),
        (login_event, dict(actor_id=None, succeeded="yes")),
        (
            admin_operation,
            dict(actor_id="admin-1", action="admin.change_role", target_user_id="user-1"),
        ),
        (admin_operation, dict(actor_id=None, action="admin.suspend", target_user_id="user-1")),
        (
            payment_event,
            dict(
                actor_id="buyer-1",
                order_id="order-1",
                charge_id=None,
                status="Approved",
                amount_cents=100,
            ),
        ),
        (
            order_state_change,
            dict(
                actor_id="seller-1",
                order_id="order-1",
                action="order.cancel",
                from_state="Paid",
                to_state="Failed",
            ),
        ),
    ],
)
def test_helpers_reject_invalid_semantics(audit, helper, kwargs):
    with pytest.raises(ValueError):
        helper(**kwargs)
    assert not audit


def test_known_event_cannot_omit_target_or_mislabel_resource_type(audit):
    with pytest.raises(ValueError):
        admin_operation(actor_id="admin-1", action="admin.suspend", target_user_id=None)
    with pytest.raises(ValueError):
        emit(
            "order_state_change",
            actor_id="buyer-1",
            action="order.deliver",
            resource_type="User",
            resource_id="order-1",
            from_state="Shipped",
            to_state="Delivered",
        )
    assert audit == []


def test_cli_audit_can_have_no_request_id():
    app = Flask("cli-audit")
    rows = []

    class Logger:
        def info(self, value):
            rows.append(json.loads(value))

    app.extensions["audit_logger"] = Logger()
    with app.app_context():
        emit("maintenance", actor_id="operator-1")
    assert rows[0]["request_id"] is None
