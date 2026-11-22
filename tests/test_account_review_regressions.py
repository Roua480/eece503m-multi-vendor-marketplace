"""Account PR review regressions plus the real coupon-preview handoff."""

import json

import pytest
from sqlalchemy import select

from marketplace.models import Coupon, CouponUse, Product, User, db
from tests.checkout_fakes import FakeGateway, ports
from tests.conftest import csrf, login
from tests.test_accounts import NEW_PASSWORD, REGISTRATION, bootstrap


@pytest.mark.parametrize("field", ["full_name", "email", "phone", "password"])
@pytest.mark.parametrize(
    "surrogate", ["\ud800", "\udfff", "\x00"], ids=["high-surrogate", "low-surrogate", "nul"]
)
def test_registration_rejects_unpaired_surrogates_without_creating_accounts(
    app, client, field, surrogate
):
    value = surrogate + "@example.test" if field == "email" else surrogate * 12
    response = client.post(
        "/api/auth/register", json=REGISTRATION | {field: value}, headers=csrf(client)
    )
    assert response.status_code == 422
    with app.app_context():
        assert len(list(db.session.scalars(select(User)))) == 5


@pytest.mark.parametrize("app", [True], indirect=True)
@pytest.mark.parametrize("field", ["email", "password"])
def test_login_surrogates_cannot_crash_rate_keys_or_hashing(client, field):
    payload = {"email": "buyer@demo.local", "password": NEW_PASSWORD}
    payload[field] = "\ud800@example.test" if field == "email" else "\ud800" * 12
    assert client.post("/api/auth/login", json=payload, headers=csrf(client)).status_code == 422


def test_valid_unicode_account_fields_are_preserved(client):
    payload = REGISTRATION | {
        "full_name": "\u0645\u0634\u062a\u0631\u064a \U0001f600",
        "password": "\U0001f600" * 12,
    }
    response = client.post("/api/auth/register", json=payload, headers=csrf(client))
    assert response.status_code == 201
    assert response.json["user"]["full_name"] == payload["full_name"]


@pytest.mark.parametrize(
    "operation,field",
    [("password", "current_password"), ("password", "new_password"), ("application", "store_name")],
)
def test_authenticated_account_fields_reject_unpaired_surrogates(client, operation, field):
    login(client)
    if operation == "password":
        payload = {"current_password": NEW_PASSWORD, "new_password": NEW_PASSWORD} | {
            field: "\ud800" * 12
        }
        response = client.patch("/api/auth/password", json=payload, headers=csrf(client))
    else:
        response = client.post(
            "/api/seller/application", json={field: "\ud800"}, headers=csrf(client)
        )
    assert response.status_code == 422


@pytest.mark.parametrize("action", ["verify", "suspend", "reactivate", "logout"])
@pytest.mark.parametrize(
    "body,status",
    [
        ("{}", 200),
        ('{"unexpected":true}', 422),
        ("[]", 422),
        ("null", 422),
        ("{", 400),
        ("oversized", 413),
    ],
)
def test_chunked_body_validation_is_enforced_before_account_mutation(
    app, client, action, body, status
):
    assert bootstrap(client).status_code == 200
    with app.app_context():
        user = db.session.scalar(
            select(User).where(User.seed_key == ("unverified" if action == "verify" else "buyer"))
        )
        user_id = user.id
    path = (
        "/api/auth/logout"
        if action == "logout"
        else f"/api/admin/sellers/{user_id}/verify"
        if action == "verify"
        else f"/api/admin/accounts/{user_id}/{action}"
    )
    if body == "oversized":
        body = json.dumps({"padding": "x" * 70000})
    response = client.post(
        path,
        data=body,
        content_type="application/json",
        headers=csrf(client),
        environ_overrides={"CONTENT_LENGTH": "", "wsgi.input_terminated": True},
    )
    assert response.status_code == (204 if status == 200 and action == "logout" else status)
    if status != 200:
        assert client.get("/api/auth/me").status_code == 200
        with app.app_context():
            user = db.session.get(User, user_id)
            assert not user.suspended and not user.seller_verified


def test_role_denial_precedes_chunked_body_processing(client):
    login(client)
    response = client.post(
        "/api/admin/accounts/unknown/suspend",
        data=json.dumps({"padding": "x" * 70000}),
        content_type="application/json",
        headers=csrf(client),
        environ_overrides={"CONTENT_LENGTH": "", "wsgi.input_terminated": True},
    )
    assert response.status_code == 403


@pytest.mark.parametrize("invalid", ["\ud800", "\x00"], ids=["surrogate", "nul"])
def test_invalid_unicode_shipping_address_is_rejected_before_gateway(app, client, invalid):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = ports(gateway)
    login(client)
    product_id = client.get("/api/products").json["items"][0]["id"]
    response = client.post(
        "/api/checkout",
        json={
            "items": [{"product_id": product_id, "quantity": 1}],
            "shipping_address": invalid,
            "test_card_label": "TEST-APPROVE",
            "idempotency_key": "unicode-address-review-key",
        },
        headers=csrf(client),
    )
    assert response.status_code == 422
    assert response.json["error"]["details"]["payment_attempted"] is False
    assert gateway.calls == 0


def test_real_preview_is_flat_read_only_and_checkout_rechecks_eligibility(app, client):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = ports(gateway)
    login(client)
    with app.app_context():
        product_id = db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))
    items = [{"product_id": product_id, "quantity": 1}]
    for _ in range(2):
        preview = client.post(
            "/api/coupons/preview",
            json={"items": items, "coupon_code": "WELCOME10"},
            headers=csrf(client),
        )
        assert preview.status_code == 200
        assert preview.json == {
            "subtotal_cents": 2000,
            "discount_cents": 200,
            "total_cents": 1800,
            "currency": "USD",
        }
    with app.app_context():
        coupon = db.session.scalar(select(Coupon).where(Coupon.code == "WELCOME10"))
        assert coupon.uses_count == 0
        assert list(db.session.scalars(select(CouponUse))) == []
        coupon.uses_count = coupon.max_uses
        db.session.commit()
    checkout = client.post(
        "/api/checkout",
        json={
            "items": items,
            "shipping_address": "Test address",
            "test_card_label": "TEST-APPROVE",
            "coupon_code": "WELCOME10",
            "idempotency_key": "preview-is-advisory-review-key",
        },
        headers=csrf(client),
    )
    assert checkout.status_code == 409
    assert gateway.calls == 0


@pytest.mark.parametrize("html", [False, True], ids=["json", "html"])
def test_login_rejects_nul_before_querying_database(client, html):
    payload = {"email": "buyer\x00@demo.local", "password": NEW_PASSWORD}
    response = client.post(
        "/login" if html else "/api/auth/login",
        **({"data": payload} if html else {"json": payload}),
        headers=csrf(client),
    )
    assert response.status_code == 422
