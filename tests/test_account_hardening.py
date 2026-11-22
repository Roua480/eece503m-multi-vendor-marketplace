"""Word-model T07/T15/T17/T28/T29: session, throttling and page regressions."""

import json
import os
import re
import uuid

import pytest
from sqlalchemy import func, select
from werkzeug.security import generate_password_hash

from marketplace import auth as auth_module
from marketplace import create_app
from marketplace.models import Product, User, db
from marketplace.seed import DEMO_PASSWORD, seed
from tests.conftest import csrf, login
from tests.test_accounts import NEW_PASSWORD, bootstrap


def test_logout_revokes_copied_cookie_and_other_logins_but_not_other_accounts(app, client):
    buyer_id = login(client)["id"]
    second = app.test_client()
    login(second)
    seller = app.test_client()
    login(seller, "seller")
    headers = csrf(client)
    copied_cookie = client.get_cookie("session").value
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    replay = app.test_client()
    replay.set_cookie("session", copied_cookie)
    assert client.get("/api/auth/me").status_code == 401
    assert replay.get("/api/auth/me").status_code == 401
    assert second.get("/api/auth/me").status_code == 401
    assert seller.get("/api/auth/me").status_code == 200
    with app.app_context():
        assert db.session.get(User, buyer_id).session_version == 2
        seed()
        assert db.session.get(User, buyer_id).session_version == 2
    login(client)
    assert client.get("/api/auth/me").status_code == 200
    assert replay.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("html", [False, True], ids=["json-login", "form-login"])
def test_absolute_session_age_is_not_extended_by_reads_or_csrf(app, client, monkeypatch, html):
    if html:
        token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/login").text)[1]
        assert (
            client.post(
                "/login",
                data={"email": "buyer@demo.local", "password": DEMO_PASSWORD, "csrf_token": token},
            ).status_code
            == 302
        )
    else:
        login(client)
    with client.session_transaction() as current:
        issued = current["authenticated_at"]
    age = app.config["AUTH_SESSION_MAX_AGE_SECONDS"]
    assert age == 8 * 60 * 60
    monkeypatch.setattr(auth_module, "session_now", lambda: issued + age - 1)
    assert client.get("/api/auth/me").status_code == 200
    csrf(client)
    with client.session_transaction() as current:
        assert current["authenticated_at"] == issued
    monkeypatch.setattr(auth_module, "session_now", lambda: issued + age)
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/checkout").status_code == 401
    assert client.get("/").status_code == 200


@pytest.mark.parametrize("issued", [None, True, "forged", -1, 10**15])
def test_missing_malformed_or_future_session_timestamp_fails_closed(client, issued):
    login(client)
    with client.session_transaction() as current:
        if issued is None:
            current.pop("authenticated_at")
        else:
            current["authenticated_at"] = issued
    assert client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("age", [True, 0, -1, "28800", 28801])
def test_unsafe_session_lifetime_configuration_is_rejected(age):
    with pytest.raises(RuntimeError, match="AUTH_SESSION_MAX_AGE_SECONDS"):
        create_app(
            {
                "SECRET_KEY": "test-only-secret-key-" * 3,
                "SQLALCHEMY_DATABASE_URI": "sqlite://",
                "AUTH_SESSION_MAX_AGE_SECONDS": age,
            }
        )


@pytest.mark.parametrize("duplicate", ["session-token", "session-signing", "gateway-pair"])
def test_marketplace_rejects_reused_configured_secrets(duplicate):
    secret = "session-test-only-key-" * 3
    token = secret if duplicate == "session-token" else "gateway-auth-test-only-" * 3
    signing = (
        secret
        if duplicate == "session-signing"
        else token
        if duplicate == "gateway-pair"
        else "gateway-sign-test-only-" * 3
    )
    with pytest.raises(RuntimeError, match="secrets must be distinct"):
        create_app(
            {
                "SECRET_KEY": secret,
                "SQLALCHEMY_DATABASE_URI": "sqlite://",
                "GATEWAY_API_TOKEN": token,
                "PAYMENT_SIGNING_KEY": signing,
            }
        )


@pytest.mark.parametrize("operation", ["password", "bootstrap"])
def test_reverified_credentials_start_a_new_absolute_session(app, client, monkeypatch, operation):
    login(client, "admin" if operation == "bootstrap" else "buyer")
    with client.session_transaction() as current:
        issued = current["authenticated_at"]
    now = issued + app.config["AUTH_SESSION_MAX_AGE_SECONDS"] - 1
    monkeypatch.setattr(auth_module, "session_now", lambda: now)
    if operation == "bootstrap":
        response = client.post(
            "/api/admin/bootstrap",
            json={
                "current_password": DEMO_PASSWORD,
                "new_email": "fresh@example.test",
                "new_password": NEW_PASSWORD,
            },
            headers=csrf(client),
        )
    else:
        response = client.patch(
            "/api/auth/password",
            json={"current_password": DEMO_PASSWORD, "new_password": NEW_PASSWORD},
            headers=csrf(client),
        )
    assert response.status_code == 200
    with client.session_transaction() as current:
        assert current["authenticated_at"] == now
    monkeypatch.setattr(auth_module, "session_now", lambda: now + 1)
    assert client.get("/api/auth/me").status_code == 200


def test_admin_self_suspension_is_rejected_without_revoking_the_session(app, client):
    assert bootstrap(client).status_code == 200
    admin_id = client.get("/api/auth/me").json["user"]["id"]
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    response = client.post(f"/api/admin/accounts/{admin_id}/suspend", json={}, headers=csrf(client))
    assert response.status_code == 409
    assert client.get("/api/docs").status_code == 200
    with app.app_context():
        assert not db.session.get(User, admin_id).suspended
        assert db.session.get(User, admin_id).session_version == 2
    events = [r for r in records if r["event"] == "admin_operation"]
    assert len(events) == 1 and events[0]["decision"] == "deny"
    assert events[0]["reason"] == "self_suspension"


@pytest.mark.parametrize("app", [True], indirect=True)
@pytest.mark.parametrize("email", ["buyer@demo.local", "unknown@demo.local"])
def test_login_account_limit_survives_ip_rotation_and_switching_login_routes(app, client, email):
    for index in range(10):
        headers = csrf(client)
        payload = {"email": " " + email.upper() + " ", "password": "wrong-password"}
        options = {"environ_overrides": {"REMOTE_ADDR": f"192.0.2.{index + 1}"}, "headers": headers}
        response = (
            client.post("/api/auth/login", json=payload, **options)
            if index % 2 == 0
            else client.post("/login", data=payload, **options)
        )
        assert response.status_code == 401
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "wrong-password"},
        headers=csrf(client),
        environ_overrides={"REMOTE_ADDR": "192.0.2.99"},
    )
    assert response.status_code == 429
    # No permanent lockout or global bucket affecting unrelated accounts.
    response = client.post(
        "/api/auth/login",
        json={"email": "other@demo.local", "password": "wrong-password"},
        headers=csrf(client),
        environ_overrides={"REMOTE_ADDR": "192.0.2.100"},
    )
    assert response.status_code == 401


@pytest.mark.parametrize("app", [True], indirect=True)
@pytest.mark.parametrize("bootstrap_action", [False, True])
def test_current_password_guessing_is_limited_per_account(app, client, bootstrap_action):
    login(client, "admin" if bootstrap_action else "buyer")
    path = "/api/admin/bootstrap" if bootstrap_action else "/api/auth/password"
    payload = {"current_password": "wrong-password", "new_password": NEW_PASSWORD}
    if bootstrap_action:
        payload["new_email"] = "operator@example.test"
    responses = []
    for index in range(6):
        options = {
            "json": payload,
            "headers": csrf(client),
            "environ_overrides": {"REMOTE_ADDR": f"192.0.2.{index + 1}"},
        }
        response = (
            client.post(path, **options) if bootstrap_action else client.patch(path, **options)
        )
        responses.append(response.status_code)
    assert responses == [401] * 5 + [429]


@pytest.mark.parametrize("app", [True], indirect=True)
def test_registration_limit_bounds_new_account_creation(app, client):
    for index in range(11):
        response = client.post(
            "/api/auth/register",
            json={
                "full_name": "Rate test",
                "email": f"rate{index}@example.test",
                "phone": "123",
                "password": NEW_PASSWORD,
            },
            headers=csrf(client),
        )
        assert response.status_code == (201 if index < 10 else 429)
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(User)) == 15


@pytest.mark.parametrize("app", [True], indirect=True)
@pytest.mark.parametrize(
    "path,limit,status", [("/api/checkout", 10, 422), ("/api/coupons/preview", 20, 422)]
)
def test_buyer_rate_limit_survives_ip_rotation(app, client, path, limit, status):
    login(client)
    product_id = client.get("/api/products").json["items"][0]["id"]
    payload = {"items": [{"product_id": product_id, "quantity": 1}]}
    for index in range(limit + 1):
        response = client.post(
            path,
            json=payload,
            headers=csrf(client),
            environ_overrides={"REMOTE_ADDR": f"192.0.2.{index + 1}"},
        )
        assert response.status_code == (status if index < limit else 429)
    other = app.test_client()
    login(other, "unverified")
    assert other.post(path, json=payload, headers=csrf(other)).status_code == status


@pytest.mark.parametrize(
    "payload",
    [
        {"new_password": NEW_PASSWORD},
        {"current_password": DEMO_PASSWORD, "new_password": NEW_PASSWORD, "user_id": "other-user"},
        {"current_password": DEMO_PASSWORD, "new_password": NEW_PASSWORD, "roles": ["Admin"]},
        {
            "current_password": DEMO_PASSWORD,
            "new_password": NEW_PASSWORD,
            "must_reset_credentials": False,
        },
    ],
)
def test_password_tampering_cannot_select_a_target_or_privileged_branch(app, client, payload):
    user_id = login(client)["id"]
    assert client.patch("/api/auth/password", json=payload, headers=csrf(client)).status_code == 422
    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.roles == {"Buyer"} and user.session_version == 1


def test_checkout_page_escapes_stored_product_name_and_description(app, client):
    marker = '<script data-test="stored">alert(1)</script>'
    with app.app_context():
        product = db.session.scalar(select(Product).where(Product.status == "Published"))
        product.name = marker
        product.description = marker
        db.session.commit()
    login(client)
    response = client.get("/checkout")
    assert response.status_code == 200
    assert marker not in response.text
    assert response.text.count("&lt;script") == 2
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_catalog_search_attribute_is_escaped(client):
    marker = '"><img src=x onerror=alert(1)>'
    response = client.get("/", query_string={"q": marker})
    assert marker not in response.text
    assert "&lt;img" in response.text


def test_registration_uses_scrypt_and_handles_email_expansion_without_server_error(app, client):
    payload = {
        "full_name": "Hash test",
        "email": "hash@example.test",
        "phone": "123",
        "password": NEW_PASSWORD,
    }
    response = client.post("/api/auth/register", json=payload, headers=csrf(client))
    assert response.status_code == 201
    with app.app_context():
        assert db.session.get(User, response.json["user"]["id"]).password_hash.startswith("scrypt:")
    payload["email"] = "\u0130" * 246 + "@a.test"
    assert client.post("/api/auth/register", json=payload, headers=csrf(client)).status_code == 422


@pytest.mark.parametrize("html", [False, True])
def test_oversized_login_email_cannot_alias_a_valid_account(client, html):
    payload = {"email": "buyer@demo.local" + " " * 255, "password": DEMO_PASSWORD}
    headers = csrf(client)
    response = (
        client.post("/login", data=payload, headers=headers)
        if html
        else client.post("/api/auth/login", json=payload, headers=headers)
    )
    assert response.status_code == (401 if html else 422)
    assert client.get("/api/auth/me").status_code == 401


def test_html_login_rejects_unknown_fields(client):
    response = client.post(
        "/login",
        data={"email": "buyer@demo.local", "password": DEMO_PASSWORD, "roles": "Admin"},
        headers=csrf(client),
    )
    assert response.status_code == 422
    assert client.get("/api/auth/me").status_code == 401


def test_logout_rejects_unknown_fields_without_revoking_a_session(client):
    login(client)
    assert (
        client.post(
            "/api/auth/logout", json={"user_id": "someone-else"}, headers=csrf(client)
        ).status_code
        == 422
    )
    assert client.get("/api/auth/me").status_code == 200


def test_https_cookie_flags_and_minimized_user_response(app, client):
    app.config["SESSION_COOKIE_SECURE"] = True
    client.get("/api/auth/csrf", base_url="https://localhost")
    # No real TLS deployment is implied; this checks Flask's HTTPS cookie configuration.
    headers = {
        "X-CSRFToken": client.get("/api/auth/csrf", base_url="https://localhost").json[
            "csrf_token"
        ],
        "Referer": "https://localhost/login",
    }
    response = client.post(
        "/api/auth/login",
        base_url="https://localhost",
        json={"email": "buyer@demo.local", "password": DEMO_PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200
    cookie = response.headers["Set-Cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert (
        not {"password", "password_hash", "phone", "session_version"} & response.json["user"].keys()
    )


@pytest.mark.postgres
def test_postgres_logout_revocation_persists_across_independent_app_instances():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated migrated PostgreSQL test database")
    assert url.startswith("postgresql+psycopg://")
    config = {
        "TESTING": True,
        "SECRET_KEY": "postgres-account-review-key-" * 3,
        "SQLALCHEMY_DATABASE_URI": url,
        "RATELIMIT_ENABLED": False,
    }
    app = create_app(config)
    peer_app = create_app(config)
    email = f"logout-{uuid.uuid4()}@example.test"
    with app.app_context():
        user = User(
            full_name="Revocation test",
            email=email,
            phone="123",
            password_hash=generate_password_hash(NEW_PASSWORD),
        )
        db.session.add(user)
        db.session.commit()
        user_id = user.id
    try:
        first = app.test_client()
        response = first.post(
            "/api/auth/login", json={"email": email, "password": NEW_PASSWORD}, headers=csrf(first)
        )
        assert response.status_code == 200
        headers = csrf(first)
        copied = first.get_cookie("session").value
        peer = peer_app.test_client()
        peer.set_cookie("session", copied)
        assert peer.get("/api/auth/me").status_code == 200
        assert first.post("/api/auth/logout", headers=headers).status_code == 204
        assert peer.get("/api/auth/me").status_code == 401
        with peer_app.app_context():
            assert db.session.get(User, user_id).session_version == 2
    finally:
        with app.app_context():
            db.session.rollback()
            user = db.session.get(User, user_id)
            if user is not None:
                db.session.delete(user)
                db.session.commit()
            db.session.remove()
            db.engine.dispose()
        with peer_app.app_context():
            db.session.remove()
            db.engine.dispose()
