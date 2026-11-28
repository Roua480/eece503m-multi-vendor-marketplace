"""Real account handlers: role boundaries, credentials, revocation and safe output."""

import json

import pytest
from sqlalchemy import select
from werkzeug.security import check_password_hash

from marketplace.models import User, db
from marketplace.seed import DEMO_PASSWORD, seed
from tests.conftest import csrf, login

NEW_PASSWORD = "Replacement-password-503M!"
REGISTRATION = {
    "full_name": " New Buyer ",
    "email": " NEW@Example.com ",
    "phone": "+961123456",
    "password": NEW_PASSWORD,
}


def bootstrap(client):
    login(client, "admin")
    return client.post(
        "/api/admin/bootstrap",
        json={
            "current_password": DEMO_PASSWORD,
            "new_email": "operator@example.com",
            "new_password": NEW_PASSWORD,
        },
        headers=csrf(client),
    )


def test_register_normalizes_and_hashes_without_auto_login(app, client):
    response = client.post("/api/auth/register", json=REGISTRATION, headers=csrf(client))
    assert response.status_code == 201
    assert response.json["user"]["roles"] == ["Buyer"]
    assert response.json["user"]["email"] == "new@example.com"
    assert client.get("/api/auth/me").status_code == 401
    with app.app_context():
        user = db.session.get(User, response.json["user"]["id"])
        assert user.full_name == "New Buyer"
        assert check_password_hash(user.password_hash, NEW_PASSWORD)
        assert not user.is_admin and not user.is_finance and not user.is_seller
    assert (
        client.post("/api/auth/register", json=REGISTRATION, headers=csrf(client)).status_code
        == 409
    )
    assert "password" not in json.dumps(response.json) and "phone" not in response.json["user"]


@pytest.mark.parametrize(
    "changes",
    [
        {"roles": ["Admin"]},
        {"is_admin": True},
        {"seller_verified": True},
        {"password": "short"},
        {"phone": []},
        {"email": "bad@"},
        {"full_name": "  "},
        {"password": "x" * 129},
    ],
)
def test_registration_rejects_malformed_and_privileged_fields(client, changes):
    assert (
        client.post(
            "/api/auth/register", json=REGISTRATION | changes, headers=csrf(client)
        ).status_code
        == 422
    )


def test_csrf_and_authenticated_registration_denied(client):
    assert client.post("/api/auth/register", json=REGISTRATION).status_code == 400
    login(client)
    assert (
        client.post("/api/auth/register", json=REGISTRATION, headers=csrf(client)).status_code
        == 403
    )


def test_password_change_revokes_other_sessions_and_keeps_current(app, client):
    login(client)
    other = app.test_client()
    login(other)
    payload = {"current_password": DEMO_PASSWORD, "new_password": NEW_PASSWORD}
    assert (
        client.patch(
            "/api/auth/password", json=payload | {"current_password": "wrong"}, headers=csrf(client)
        ).status_code
        == 401
    )
    assert client.patch("/api/auth/password", json=payload, headers=csrf(client)).status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    assert other.get("/api/auth/me").status_code == 401
    assert (
        other.post(
            "/api/auth/login",
            json={"email": "buyer@demo.local", "password": DEMO_PASSWORD},
            headers=csrf(other),
        ).status_code
        == 401
    )
    assert (
        other.post(
            "/api/auth/login",
            json={"email": "buyer@demo.local", "password": NEW_PASSWORD},
            headers=csrf(other),
        ).status_code
        == 200
    )


def test_seller_application_retains_buyer_and_reapply_does_not_reset(app, client):
    user_id = login(client)["id"]
    response = client.post(
        "/api/seller/application", json={"store_name": " My Store "}, headers=csrf(client)
    )
    assert response.status_code == 200 and response.json["user"]["roles"] == ["Buyer", "Seller"]
    assert not response.json["user"]["seller_verified"]
    with app.app_context():
        user = db.session.get(User, user_id)
        user.seller_verified = True
        db.session.commit()
    assert (
        client.post(
            "/api/seller/application", json={"store_name": "Other"}, headers=csrf(client)
        ).status_code
        == 409
    )
    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.seller_verified and user.store_name == "My Store"


@pytest.mark.parametrize(
    "field,value",
    [
        ("new_email", "admin@demo.local"),
        ("new_password", DEMO_PASSWORD),
        ("new_email", "buyer@demo.local"),
        ("current_password", "wrong"),
    ],
)
def test_bootstrap_failure_preserves_restriction(client, field, value):
    login(client, "admin")
    response = client.post(
        "/api/admin/bootstrap",
        json={
            "current_password": DEMO_PASSWORD,
            "new_email": "operator@example.com",
            "new_password": NEW_PASSWORD,
        }
        | {field: value},
        headers=csrf(client),
    )
    assert response.status_code in {401, 409, 422}
    assert client.get("/api/auth/me").json["user"]["must_reset_credentials"]
    assert client.get("/api/docs").status_code == 403


def test_bootstrap_unlocks_admin_revokes_sessions_and_seed_preserves(app, client):
    other = app.test_client()
    login(other, "admin")
    response = bootstrap(client)
    assert response.status_code == 200 and not response.json["user"]["must_reset_credentials"]
    assert other.get("/api/auth/me").status_code == 401
    assert client.get("/api/docs").status_code == 200
    assert client.get("/api/finance/payments").status_code == 403
    assert (
        client.post(
            "/api/admin/bootstrap",
            json={
                "current_password": NEW_PASSWORD,
                "new_email": "other@example.com",
                "new_password": "Another-password-503M!",
            },
            headers=csrf(client),
        ).status_code
        == 409
    )
    with app.app_context():
        seed()
        admins = list(db.session.scalars(select(User).where(User.is_admin.is_(True))))
        assert len(admins) == 1 and admins[0].email == "operator@example.com"


def test_admin_verify_suspend_reactivate_and_audit(app, client):
    records = []

    class Logger:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Logger()
    buyer = app.test_client()
    buyer_id = login(buyer)["id"]
    seller = app.test_client()
    seller_id = login(seller, "unverified")["id"]
    assert bootstrap(client).status_code == 200
    assert client.post(f"/api/admin/sellers/{seller_id}/verify", headers=csrf(client)).json["user"][
        "seller_verified"
    ]
    assert (
        client.post(f"/api/admin/sellers/{buyer_id}/verify", headers=csrf(client)).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/admin/accounts/{buyer_id}/suspend", json={"is_admin": True}, headers=csrf(client)
        ).status_code
        == 422
    )
    assert (
        client.post(f"/api/admin/accounts/{buyer_id}/suspend", headers=csrf(client)).status_code
        == 200
    )
    assert buyer.get("/api/auth/me").status_code == 401
    assert (
        buyer.post(
            "/api/auth/login",
            json={"email": "buyer@demo.local", "password": DEMO_PASSWORD},
            headers=csrf(buyer),
        ).status_code
        == 401
    )
    assert (
        client.post(f"/api/admin/accounts/{buyer_id}/reactivate", headers=csrf(client)).status_code
        == 200
    )
    assert buyer.get("/api/auth/me").status_code == 401
    login(buyer)
    operations = [record["action"] for record in records if record["event"] == "admin_operation"]
    assert operations == [
        "admin.bootstrap",
        "admin.verify_seller",
        "admin.suspend",
        "admin.reactivate",
    ]
    assert DEMO_PASSWORD not in json.dumps(records) and NEW_PASSWORD not in json.dumps(records)


@pytest.mark.parametrize("account", ["buyer", "seller", "finance"])
def test_non_admin_cannot_operate(client, account):
    user_id = login(client, account)["id"]
    for path in (
        "bootstrap",
        f"sellers/{user_id}/verify",
        f"accounts/{user_id}/suspend",
        f"accounts/{user_id}/reactivate",
    ):
        assert client.post("/api/admin/" + path, json={}, headers=csrf(client)).status_code == 403


def test_pages_assets_and_checkout_filtering(client):
    assert client.get("/register").status_code == 200
    assert client.get("/assets/accounts.js").status_code == 200
    assert client.get("/checkout").status_code == 401
    login(client, "seller")
    page = client.get("/checkout")
    assert page.status_code == 200
    assert "data-product=" not in page.text  # All seeded published products belong to this seller.
    assert 'id="password-change"' not in page.text
    assert 'id="password-change"' in client.get("/account").text
    assert '<a href="/orders">Check My orders</a>' in page.text
    assert "A missing order does not mean you were not charged." in page.text
    assert "script-src 'unsafe-inline'" not in page.headers["Content-Security-Policy"]


def test_password_change_alone_does_not_clear_admin_bootstrap(client):
    login(client, "admin")
    assert (
        client.patch(
            "/api/auth/password",
            json={"current_password": DEMO_PASSWORD, "new_password": NEW_PASSWORD},
            headers=csrf(client),
        ).status_code
        == 200
    )
    assert client.get("/api/auth/me").json["user"]["must_reset_credentials"]
    assert client.get("/api/docs").status_code == 403
    assert (
        client.post(
            "/api/admin/bootstrap",
            json={
                "current_password": NEW_PASSWORD,
                "new_email": "operator@example.com",
                "new_password": DEMO_PASSWORD,
            },
            headers=csrf(client),
        ).status_code
        == 422
    )


def test_fresh_session_recheck_stops_stale_password_write(app, client, monkeypatch):
    from marketplace import accounts

    user_id = login(client)["id"]
    original = accounts.locked_user

    def revoked(user_id):
        user = original(user_id)
        user.session_version += 1
        db.session.commit()
        return user

    monkeypatch.setattr(accounts, "locked_user", revoked)
    response = client.patch(
        "/api/auth/password",
        json={"current_password": DEMO_PASSWORD, "new_password": NEW_PASSWORD},
        headers=csrf(client),
    )
    assert response.status_code == 403
    with app.app_context():
        assert check_password_hash(db.session.get(User, user_id).password_hash, DEMO_PASSWORD)
