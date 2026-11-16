"""Real routes/DB loaders with test-only 204 sentinels after the permission gate.

Replacing only feature handlers keeps these tests independent of teammates' business
implementations. Passing a gate never claims that shipping/checkout actually worked.
"""

import json
import uuid
from functools import wraps

import pytest
from sqlalchemy import select

from marketplace.models import Order, Product, User, db
from marketplace.policy import POLICIES, authorize, protected
from tests.conftest import csrf, login


@pytest.fixture(autouse=True)
def authorization_only_views(app, monkeypatch):
    actions = {
        "product.publish",
        "product.update",
        "product.list_own",
        "order.view_buyer",
        "order.view_seller",
        "order.ship",
        "order.deliver",
        "checkout.create",
    }
    for endpoint, view in list(app.view_functions.items()):
        if getattr(view, "policy_action", None) in actions:

            @wraps(view)
            def reached(**kwargs):
                return "", 204

            monkeypatch.setitem(app.view_functions, endpoint, reached)


@pytest.fixture
def resources(app, demo_hash):
    with app.app_context():
        users = {u.email.split("@")[0]: u for u in db.session.scalars(select(User))}
        other = User(
            full_name="Other Buyer", email="other@demo.local", phone="123", password_hash=demo_hash
        )
        db.session.add(other)
        db.session.flush()
        ids = {"buyer": users["buyer"].id, "seller": users["seller"].id, "other": other.id}
        for status in ("Paid", "Failed", "Shipped", "Delivered"):
            order = Order(
                buyer_id=ids["buyer"],
                seller_id=ids["seller"],
                status=status,
                shipping_address="Test address not for logs",
                subtotal_cents=2000,
                discount_cents=0,
                total_cents=2000,
                tracking_number="TRACK-1" if status in {"Shipped", "Delivered"} else None,
            )
            db.session.add(order)
            db.session.flush()
            ids[status] = order.id
        for p in db.session.scalars(select(Product)):
            ids[p.name] = p.id
        db.session.commit()
        return ids


@pytest.mark.parametrize(
    "account,expected", [("buyer", 204), ("other", 403), ("seller", 403), ("finance", 403)]
)
def test_buyer_order_detail_uses_database_owner(app, client, resources, account, expected):
    login(client, account)
    response = client.get(
        f"/api/buyer/orders/{resources['Paid']}?buyer_id={resources['other']}&role=Admin"
    )
    assert response.status_code == expected


@pytest.mark.parametrize(
    "account,expected", [("seller", 204), ("unverified", 403), ("buyer", 403), ("finance", 403)]
)
def test_seller_order_detail_uses_database_owner(client, resources, account, expected):
    login(client, account)
    response = client.get(f"/api/seller/orders/{resources['Paid']}?seller_id={resources['seller']}")
    assert response.status_code == expected


@pytest.mark.parametrize(
    "state,expected", [("Paid", 204), ("Failed", 403), ("Shipped", 403), ("Delivered", 403)]
)
def test_shipping_gate_reads_actual_order_state(app, client, resources, state, expected):
    login(client, "seller")
    response = client.post(
        f"/api/seller/orders/{resources[state]}/ship",
        json={"tracking_number": "TRACK-2", "status": "Paid"},
        headers=csrf(client),
    )
    assert response.status_code == expected
    with app.app_context():
        assert db.session.get(Order, resources[state]).status == state


@pytest.mark.parametrize(
    "state,expected", [("Paid", 403), ("Failed", 403), ("Shipped", 204), ("Delivered", 403)]
)
def test_delivery_gate_reads_actual_order_state(app, client, resources, state, expected):
    login(client)
    response = client.post(
        f"/api/buyer/orders/{resources[state]}/deliver",
        json={"status": "Shipped"},
        headers=csrf(client),
    )
    assert response.status_code == expected
    with app.app_context():
        assert db.session.get(Order, resources[state]).status == state


@pytest.mark.parametrize(
    "account,action,state",
    [
        ("unverified", "ship", "Paid"),
        ("other", "deliver", "Shipped"),
    ],
)
def test_correct_state_cannot_override_wrong_owner(client, resources, account, action, state):
    login(client, account)
    area = "seller" if action == "ship" else "buyer"
    response = client.post(
        f"/api/{area}/orders/{resources[state]}/{action}",
        json={"buyer_id": resources["buyer"], "seller_id": resources["seller"]},
        headers=csrf(client),
    )
    assert response.status_code == 403


def test_publish_ignores_forged_verification_and_owner(client, resources):
    login(client, "unverified")
    headers = csrf(client)
    forged = {
        "seller_verified": True,
        "roles": ["Admin", "Seller"],
        "seller_id": resources["seller"],
    }
    assert (
        client.post(
            f"/api/seller/products/{resources['Private Draft']}/publish",
            json=forged,
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/seller/products/{resources['Demo Notebook']}", json=forged, headers=headers
        ).status_code
        == 403
    )


def test_database_verification_changes_apply_to_existing_session(app, client, resources):
    user_id = login(client, "unverified")["id"]
    path = f"/api/seller/products/{resources['Private Draft']}/publish"
    assert client.post(path, json={}, headers=csrf(client)).status_code == 403
    with app.app_context():
        db.session.get(User, user_id).seller_verified = True
        db.session.commit()
    assert client.post(path, json={}, headers=csrf(client)).status_code == 204
    with app.app_context():
        db.session.get(User, user_id).seller_verified = False
        db.session.commit()
    assert (
        client.post(path, json={"seller_verified": True}, headers=csrf(client)).status_code == 403
    )


def test_database_role_removal_applies_to_existing_session(app, client, resources):
    user_id = login(client, "seller")["id"]
    assert client.get("/api/seller/products").status_code == 204
    with app.app_context():
        user = db.session.get(User, user_id)
        user.is_seller = False
        user.seller_verified = False
        db.session.commit()
    assert client.get("/api/seller/products?roles=Seller").status_code == 403
    assert client.get("/api/auth/me").json["user"]["roles"] == ["Buyer"]


def test_self_purchase_cannot_be_bypassed_by_claiming_another_seller(client, resources):
    login(client, "seller")
    response = client.post(
        "/api/checkout",
        json={
            "items": [{"product_id": resources["Demo Notebook"], "quantity": 1}],
            "seller_id": resources["other"],
            "buyer_id": resources["buyer"],
        },
        headers=csrf(client),
    )
    assert response.status_code == 403


def test_checkout_decision_log_contains_only_database_product_ids(app, client, resources):
    records = []

    class Logger:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Logger()
    login(client)
    payload = {
        "items": [{"product_id": resources["Demo Notebook"], "quantity": 1}],
        "shipping_address": "PRIVATE-SHIPPING-ADDRESS",
        "test_card_label": "TEST-APPROVE",
    }
    assert client.post("/api/checkout", json=payload, headers=csrf(client)).status_code == 204
    record = next(r for r in records if r.get("action") == "checkout.create")
    assert record["resource_ids"] == [resources["Demo Notebook"]]
    assert record["policy"] == "P3" and record["decision"] == "allow"
    assert "PRIVATE-SHIPPING-ADDRESS" not in json.dumps(records)
    assert "TEST-APPROVE" not in json.dumps(records)


def test_rbac_rejection_does_not_load_resource_context(app, client):
    def forbidden_loader():
        pytest.fail("An RBAC-denied route must not even load its resource")

    @app.get("/test-only/seller")
    @protected("product.update", forbidden_loader)
    def feature():
        pytest.fail("Feature must not run")

    login(client)
    assert client.get("/test-only/seller").status_code == 403


def test_locked_policy_recheck_uses_refreshed_state_without_committing(app, resources):
    from sqlalchemy.orm import Session

    with app.app_context():
        request_session = db.session()
        user = request_session.get(User, resources["seller"])
        cached = request_session.get(Order, resources["Paid"])
        assert authorize(user, "order.ship", {"resource": cached})
        # Another transaction commits a new state. The policy itself does not lock/refresh.
        with Session(db.engine) as writer:
            writer.get(Order, resources["Paid"]).status = "Shipped"
            writer.get(Order, resources["Paid"]).tracking_number = "TRACK-OTHER"
            writer.commit()
        fresh = request_session.scalar(
            select(Order)
            .where(Order.id == cached.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        assert not authorize(user, "order.ship", {"resource": fresh})
        assert request_session.in_transaction()  # authorize did not commit/rollback it.
        request_session.rollback()


def test_missing_order_is_not_disclosed(client, resources):
    login(client)
    assert client.get(f"/api/buyer/orders/{uuid.uuid4()}").status_code == 403


def test_session_claims_cannot_override_database_roles(client, resources):
    login(client)
    with client.session_transaction() as session:
        session["roles"] = ["Admin", "Seller"]
        session["seller_verified"] = True
        session["seller_id"] = resources["seller"]
    assert client.get("/api/seller/products").status_code == 403
    assert client.get("/api/auth/me").json["user"]["roles"] == ["Buyer"]


def test_tampered_session_cookie_is_not_authenticated(client, resources):
    login(client)
    client.set_cookie("session", "not-a-valid-signed-cookie")
    assert client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("policy", ["P1", "P2", "P3", "P4"])
def test_each_policy_failure_denies_real_route_and_logs_only_safe_reason(
    app, client, resources, monkeypatch, policy
):
    account = "seller" if policy in {"P1", "P2"} else "buyer"
    login(client, account)
    records = []

    class Logger:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Logger()

    def broken(*args):
        raise RuntimeError("PRIVATE-INTERNAL-FAILURE")

    monkeypatch.setitem(POLICIES, policy, broken)
    if policy in {"P1", "P2"}:
        path = f"/api/seller/products/{resources['Demo Notebook']}/publish"
        payload = {}
    elif policy == "P3":
        path = "/api/checkout"
        payload = {"items": [{"product_id": resources["Demo Notebook"], "quantity": 1}]}
    else:
        path = f"/api/buyer/orders/{resources['Shipped']}/deliver"
        payload = {}
    response = client.post(path, json=payload, headers=csrf(client))
    assert response.status_code == 403
    decisions = [r for r in records if r.get("policy") == policy]
    assert len(decisions) == 1 and decisions[0]["decision"] == "deny"
    assert decisions[0]["reason"] == "policy_error"
    assert "PRIVATE-INTERNAL-FAILURE" not in json.dumps(records) + response.text


def test_malformed_route_action_denies_and_logs_without_rejected_value(app, client):
    records = []

    class Logger:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Logger()

    @app.get("/test-only/bad-action")
    @protected("PRIVATE KEY IN ACTION")
    def unreachable():
        pytest.fail("An invalid action must never reach its handler")

    assert client.get("/test-only/bad-action").status_code == 401
    assert records[-1]["action"] == "invalid_action"
    assert records[-1]["decision"] == "deny"
    assert "PRIVATE KEY" not in json.dumps(records)
