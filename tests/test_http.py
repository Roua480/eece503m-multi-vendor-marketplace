import json
import re

import pytest
from sqlalchemy import select

from marketplace.audit import emit
from marketplace.models import Product, User, db
from marketplace.policy import protected
from marketplace.seed import DEMO_PASSWORD, seed
from tests.conftest import csrf, login


def test_health_catalog_search_and_security_headers(client):
    assert client.get("/healthz").json == {"status": "ok", "service": "marketplace"}
    response = client.get("/")
    assert response.status_code == 200
    assert b"Private Draft" not in response.data
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    items = client.get("/api/products?q=Notebook").json["items"]
    assert len(items) == 1 and items[0]["name"] == "Demo Notebook"
    assert client.get("/api/products?q=%25").json["items"] == []


def test_catalog_template_escapes_untrusted_names(app, client):
    with app.app_context():
        product = db.session.scalar(select(Product).where(Product.status == "Published"))
        product.name = "<script>alert(1)</script>"
        db.session.commit()
    response = client.get("/")
    assert b"<script>alert(1)</script>" not in response.data
    assert b"&lt;script&gt;" in response.data


def test_draft_hidden_from_visitor_and_visible_to_owner(app, client):
    with app.app_context():
        draft_id = db.session.scalar(select(Product.id).where(Product.status == "Draft"))
    assert client.get(f"/api/products/{draft_id}").status_code == 404
    login(client, "unverified")
    assert client.get(f"/api/products/{draft_id}").json["product"]["status"] == "Draft"


def test_login_logout_and_rotated_csrf(client):
    old_headers = csrf(client)
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "buyer@demo.local", "password": DEMO_PASSWORD},
            headers=old_headers,
        ).status_code
        == 200
    )
    assert client.get("/api/auth/me").json["user"]["roles"] == ["Buyer"]
    assert client.post("/api/auth/logout", headers=old_headers).status_code == 400
    assert client.post("/api/auth/logout", headers=csrf(client)).status_code == 204
    assert client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "missing@demo.local", "password": "wrong"},
        {"email": "buyer@demo.local", "password": "wrong"},
    ],
)
def test_login_failures_are_generic(client, payload):
    response = client.post("/api/auth/login", json=payload, headers=csrf(client))
    assert response.status_code == 401
    assert response.json["error"]["message"] == "Invalid email or password."


@pytest.mark.parametrize(
    "payload",
    [[], None, {"email": [], "password": "x"}, {"email": "x", "password": "x", "roles": ["Admin"]}],
)
def test_login_rejects_malformed_and_extra_input(client, payload):
    response = client.post(
        "/api/auth/login",
        data=json.dumps(payload),
        content_type="application/json",
        headers=csrf(client),
    )
    assert response.status_code == 422


def test_csrf_required_for_login(client):
    assert (
        client.post(
            "/api/auth/login", json={"email": "buyer@demo.local", "password": DEMO_PASSWORD}
        ).status_code
        == 400
    )


def test_html_login_form(client):
    page = client.get("/login")
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.text)[1]
    response = client.post(
        "/login", data={"email": "buyer@demo.local", "password": DEMO_PASSWORD, "csrf_token": token}
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    assert client.get("/api/auth/me").status_code == 200


@pytest.mark.parametrize(
    "account,destination",
    [
        ("buyer", "/"),
        ("seller", "/"),
        ("unverified", "/"),
        ("finance", "/"),
        ("admin", "/api/auth/me"),
    ],
)
def test_browser_login_uses_fixed_safe_landing_and_preserves_admin_bootstrap(
    client, account, destination
):
    response = client.post(
        "/login?next=https://untrusted.example/",
        data={"email": f"{account}@demo.local", "password": DEMO_PASSWORD},
        headers=csrf(client),
    )
    assert response.status_code == 302 and response.headers["Location"] == destination
    landing = client.get(destination)
    assert landing.status_code == 200
    if destination == "/":
        assert landing.mimetype == "text/html" and "Souq" in landing.text
    else:
        assert landing.json["user"]["must_reset_credentials"] is True


def test_suspension_invalidates_existing_session_and_blocks_login(app, client):
    user_id = login(client)["id"]
    with app.app_context():
        user = db.session.get(User, user_id)
        user.suspended = True
        user.session_version += 1
        db.session.commit()
    assert client.get("/api/auth/me").status_code == 401
    response = client.post(
        "/api/auth/login",
        json={"email": "buyer@demo.local", "password": DEMO_PASSWORD},
        headers=csrf(client),
    )
    assert response.status_code == 401
    with app.app_context():
        user = db.session.get(User, user_id)
        user.suspended = False
        db.session.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_password_version_revokes_session(app, client):
    user_id = login(client)["id"]
    with app.app_context():
        user = db.session.get(User, user_id)
        user.session_version += 1
        db.session.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_admin_reset_and_separation_of_duties(client):
    login(client, "admin")
    response = client.post("/api/admin/accounts/no-user/suspend", json={}, headers=csrf(client))
    assert (
        response.status_code == 403
        and response.json["error"]["code"] == "credential_reset_required"
    )
    assert client.post("/api/admin/bootstrap", json={}, headers=csrf(client)).status_code == 422
    assert client.get("/api/finance/payments").status_code == 403


def test_no_unprotected_route_can_run(app, client):
    app.add_url_rule("/accidentally-unprotected", view_func=lambda: "secret")
    response = client.get("/accidentally-unprotected")
    assert response.status_code == 403 and b"secret" not in response.data


def test_context_failure_is_denied_before_feature(app, client):
    def broken():
        raise RuntimeError("sensitive database details")

    @app.get("/broken-context")
    @protected("catalog.browse", broken)
    def feature():
        pytest.fail("Feature must not run")

    response = client.get("/broken-context")
    assert response.status_code == 401
    assert b"sensitive database" not in response.data


def test_unknown_routes_preserve_404_and_transport_options(client):
    assert client.get("/not-a-route").status_code == 404
    assert client.open("/api/auth/me", method="OPTIONS").status_code == 401
    assert client.head("/api/products").status_code == 200


def test_buyer_order_history_access_does_not_grant_staff_permissions(client):
    login(client)
    verify = "/api/admin/sellers/11111111-1111-4111-8111-111111111111/verify"
    assert client.post(verify, json={}, headers=csrf(client)).status_code == 403
    assert client.post("/api/finance/coupons", json={}, headers=csrf(client)).status_code == 403
    response = client.get("/api/buyer/orders")
    assert response.status_code == 200 and response.json == {"items": [], "next_after": None}


@pytest.mark.parametrize(
    "body,content_type,status",
    [
        ("{", "application/json", 400),
        ("{}", "text/plain", 415),
        ('{"items":[],"padding":"' + "x" * 70000 + '"}', "application/json", 413),
        ('{"items":[]}', "application/json", 422),
        ('{"items":[{"product_id":[],"quantity":1}]}', "application/json", 422),
    ],
    ids=[
        "malformed-json",
        "wrong-media-type",
        "oversized-body",
        "empty-items",
        "invalid-product-id",
    ],
)
def test_checkout_context_preserves_documented_input_errors(client, body, content_type, status):
    login(client)
    response = client.post(
        "/api/checkout", data=body, content_type=content_type, headers=csrf(client)
    )
    assert response.status_code == status
    assert "error" in response.json


def test_checkout_context_rejects_boolean_quantities_and_duplicates(client):
    login(client)
    product_id = client.get("/api/products").json["items"][0]["id"]
    headers = csrf(client)
    assert (
        client.post(
            "/api/checkout",
            json={"items": [{"product_id": product_id, "quantity": True}]},
            headers=headers,
        ).status_code
        == 422
    )
    item = {"product_id": product_id, "quantity": 1}
    assert (
        client.post("/api/checkout", json={"items": [item, item]}, headers=headers).status_code
        == 422
    )


def test_unauthenticated_docs_denied_and_authenticated_spec_available(client):
    assert client.get("/api/openapi.yaml").status_code == 401
    login(client)
    response = client.get("/api/openapi.yaml")
    assert response.status_code == 200 and b"openapi: 3.0.3" in response.data


def test_audit_records_decisions_and_no_credentials(app, client):
    records = []

    class Logger:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Logger()
    client.get("/api/auth/me")
    login(client)
    client.get("/api/auth/me")
    decisions = [r for r in records if r["event"] == "authorization"]
    assert any(r["decision"] == "allow" for r in decisions)
    assert any(r["decision"] == "deny" and r["policy"] == "RBAC" for r in decisions)
    assert any(r["event"] == "login_succeeded" for r in records)
    assert all(r["request_id"] for r in records)
    encoded = json.dumps(records)
    assert (
        DEMO_PASSWORD not in encoded
        and "password_hash" not in encoded
        and "csrf_token" not in encoded
    )
    with app.app_context(), pytest.raises(ValueError):
        emit("bad_event", password="never log me")


def test_seed_is_repeatable_without_resetting_existing_state(app):
    with app.app_context():
        user = db.session.scalar(select(User).where(User.email == "buyer@demo.local"))
        user.password_hash = "preserve-existing-hash"
        product = db.session.scalar(select(Product).where(Product.name == "Last Unit"))
        product.stock = 0
        db.session.commit()
        seed()
        assert (
            db.session.scalar(select(User).where(User.id == user.id)).password_hash
            == "preserve-existing-hash"
        )
        assert db.session.get(Product, product.id).stock == 0
        assert len(list(db.session.scalars(select(User)))) == 5


def test_seed_does_not_recreate_default_admin_after_email_reset(app):
    with app.app_context():
        admin = db.session.scalar(select(User).where(User.is_admin.is_(True)))
        admin.email = "changed-admin@example.com"
        admin.must_reset_credentials = False
        db.session.commit()
        seed()
        assert len(list(db.session.scalars(select(User).where(User.is_admin.is_(True))))) == 1
        assert db.session.scalar(select(User).where(User.email == "admin@demo.local")) is None
        assert not db.session.get(User, admin.id).must_reset_credentials


@pytest.mark.parametrize("app", [True], indirect=True)
def test_login_rate_limit_is_enforced(app, client):
    headers = csrf(client)
    statuses = [
        client.post(
            "/api/auth/login",
            json={"email": "none@demo.local", "password": "wrong"},
            headers=headers,
        ).status_code
        for _ in range(6)
    ]
    assert statuses[:5] == [401] * 5
    assert statuses[5] == 429


@pytest.mark.parametrize("app", [True], indirect=True)
def test_checkout_and_coupon_rate_limits_are_independent(app, client):
    login(client)
    product_id = client.get("/api/products").json["items"][0]["id"]
    payload = {"items": [{"product_id": product_id, "quantity": 1}]}
    headers = csrf(client)
    checkout = [
        client.post("/api/checkout", json=payload, headers=headers).status_code for _ in range(11)
    ]
    # Checkout is implemented: this incomplete body is a 422, still rate-limited at 10/min.
    assert checkout[:10] == [422] * 10
    assert checkout[10] == 429
    preview = [
        client.post("/api/coupons/preview", json=payload, headers=headers).status_code
        for _ in range(21)
    ]
    # Preview is implemented: this body lacks coupon_code (422), still limited at 20/min.
    assert preview[:20] == [422] * 20
    assert preview[20] == 429
