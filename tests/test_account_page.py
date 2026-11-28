"""Dedicated account page keeps existing grants, form contracts and account APIs."""

import pytest

from marketplace.models import User, db
from tests.conftest import csrf, login
from tests.test_souq_review_corrections import Controls


@pytest.mark.parametrize(
    "role,status",
    [
        (None, 401),
        ("buyer", 200),
        ("seller", 200),
        ("unverified", 200),
        ("finance", 403),
        ("admin", 403),
    ],
)
def test_account_page_preserves_original_buyer_and_seller_access(client, role, status):
    if role:
        login(client, role)
    assert client.get("/account").status_code == status


@pytest.mark.parametrize("role", ["buyer", "seller", "unverified"])
def test_settings_are_separate_and_navigation_targets_the_new_page(app, client, role):
    actor = login(client, role)
    payload = '<script>alert("account")</script>'
    with app.app_context():
        user = db.session.get(User, actor["id"])
        user.full_name = payload
        if user.is_seller:
            user.store_name = payload
        db.session.commit()
    account = client.get("/account")
    checkout = client.get("/checkout")
    assert account.status_code == checkout.status_code == 200
    # The settings page does not reflect stored profile text into markup or attributes.
    assert payload not in account.text
    forms = Controls(account.text)
    ids = {form.get("id") for form in forms.forms}
    expected = {"phone-start", "phone-check", "password-change"}
    if role == "buyer":
        expected.add("seller-application")
    assert ids == expected
    for form_id in expected:
        assert f'id="{form_id}"' not in checkout.text
    assert 'id="logout"' in account.text and 'id="logout"' not in checkout.text
    assert 'id="result"' in account.text and '/assets/accounts.js" defer' in account.text
    assert 'id="checkout"' not in account.text and 'id="pay"' not in account.text
    assert 'id="checkout"' in checkout.text and 'id="payment-recovery"' in checkout.text
    assert 'aria-label="Account" href="/account"' in checkout.text
    assert "unsafe-inline" not in account.headers["Content-Security-Policy"]
    if role != "buyer":
        assert 'href="/account"' in client.get("/seller").text
    else:
        assert 'href="/account#seller-application"' in client.get("/").text


@pytest.mark.parametrize("change", ["suspended", "revoked", "role_removed"])
def test_account_page_rechecks_session_and_database_roles(app, client, change):
    user_id = login(client)["id"]
    with app.app_context():
        user = db.session.get(User, user_id)
        if change == "suspended":
            user.suspended = True
        elif change == "revoked":
            user.session_version += 1
        else:
            user.is_buyer = False
            user.is_finance = True
        db.session.commit()
    assert client.get("/account").status_code == (403 if change == "role_removed" else 401)


def test_account_page_keeps_password_mutation_csrf_and_session_behavior(client):
    login(client)
    assert client.get("/account").status_code == 200
    payload = {"current_password": "DemoOnly-503M!2026", "new_password": "AccountPage-Test!2026"}
    assert client.patch("/api/auth/password", json=payload).status_code == 400
    response = client.patch("/api/auth/password", json=payload, headers=csrf(client))
    assert response.status_code == 200
    assert client.get("/account").status_code == 200
