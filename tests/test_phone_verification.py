"""SMS trust boundaries and cross-account coupon eligibility (T07/T15/T27)."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
from sqlalchemy import select

from marketplace import create_app
from marketplace.models import CouponUse, Product, User, db
from marketplace.phone import TwilioVerify, VerificationUnavailable, identity
from marketplace.seed import DEMO_PASSWORD
from marketplace.services.coupons import quote_coupon
from marketplace.services.errors import ConflictError, ValidationError
from shared.identifiers import utcnow
from tests import checkout_fakes
from tests.checkout_fakes import FakeGateway
from tests.conftest import csrf, login

PHONE = "+96170123456"
SID = "VE" + "a" * 32
SETTINGS = {
    "TWILIO_ACCOUNT_SID": "AC" + "a" * 32,
    "TWILIO_AUTH_TOKEN": "b" * 32,
    "TWILIO_VERIFY_SERVICE_SID": "VA" + "c" * 32,
    "PHONE_IDENTITY_HMAC_KEY": "d" * 40,
}


@pytest.fixture
def verifier(app):
    app.config.update(SETTINGS)
    fake = SimpleNamespace(start=Mock(return_value=SID), check=Mock(return_value=True))
    app.extensions["phone_verifier"] = fake
    return fake


def start(client, phone=PHONE, password=DEMO_PASSWORD):
    return client.post(
        "/api/auth/phone/verification",
        json={"phone": phone, "current_password": password},
        headers=csrf(client),
    )


def check(client, code="123456"):
    return client.post(
        "/api/auth/phone/verification/check", json={"code": code}, headers=csrf(client)
    )


def test_full_flow_binds_phone_and_consumes_challenge(app, client, verifier):
    login(client)
    assert start(client).json == {"status": "pending"}
    verifier.start.assert_called_once_with(PHONE)
    assert client.get("/api/auth/phone").json["verified"] is False
    assert check(client).json == {"status": "verified"}
    verifier.check.assert_called_once_with(PHONE, SID, "123456")
    assert client.get("/api/auth/phone").json["verified"] is True
    assert check(client).status_code == 422
    assert verifier.check.call_count == 1
    with app.app_context():
        user = db.session.scalar(select(User).where(User.seed_key == "buyer"))
        assert user.verified_phone_key == identity(PHONE)
        assert user.phone_verification_sid is None


@pytest.mark.parametrize(
    "phone", ["123", "0096170123456", "+096170123456", "+961 70 123456", None, "\ud800"]
)
def test_invalid_destinations_do_not_send(client, verifier, phone):
    login(client)
    assert start(client, phone=phone).status_code == 422
    verifier.start.assert_not_called()


def test_current_password_and_csrf_required(client, verifier):
    login(client)
    assert start(client, password="incorrect").status_code == 401
    assert (
        client.post(
            "/api/auth/phone/verification", json={"phone": PHONE, "current_password": DEMO_PASSWORD}
        ).status_code
        == 400
    )
    verifier.start.assert_not_called()


@pytest.mark.parametrize("account", [None, "admin", "finance"])
def test_phone_routes_enforce_buyer_role(client, verifier, account):
    if account:
        login(client, account)
    response = start(client)
    assert response.status_code in (401, 403)
    verifier.start.assert_not_called()


@pytest.mark.parametrize(
    "reason", ["expired", "wrong_version", "absent", "bad_code", "provider_denied"]
)
def test_rejected_checks_never_verify(app, client, verifier, reason):
    login(client)
    assert start(client).status_code == 200
    with app.app_context():
        user = db.session.scalar(select(User).where(User.seed_key == "buyer"))
        if reason == "expired":
            user.phone_verification_expires_at = utcnow() - timedelta(seconds=1)
        if reason == "wrong_version":
            user.phone_verification_version -= 1
        if reason == "absent":
            user.phone_verification_sid = None
        db.session.commit()
    verifier.check.return_value = reason != "provider_denied"
    assert check(client, "12345x" if reason == "bad_code" else "123456").status_code == 422
    assert client.get("/api/auth/phone").json["verified"] is False
    if reason != "provider_denied":
        verifier.check.assert_not_called()


def test_phone_change_invalidates_verification_and_other_sessions(app, client, verifier):
    second = app.test_client()
    login(client)
    login(second)
    assert start(client).status_code == 200
    assert check(client).status_code == 200
    assert second.get("/api/auth/me").status_code == 401
    assert start(client, phone="+96170123457").status_code == 200
    assert client.get("/api/auth/phone").json["verified"] is False


@pytest.mark.parametrize("step", ["start", "check"])
def test_provider_failure_is_safe_and_rolls_back(app, client, verifier, step):
    login(client)
    if step == "check":
        assert start(client).status_code == 200
    getattr(verifier, step).side_effect = VerificationUnavailable()
    response = start(client) if step == "start" else check(client)
    assert response.status_code == 503
    assert "TWILIO" not in response.get_data(as_text=True)
    with app.app_context():
        user = db.session.scalar(select(User).where(User.seed_key == "buyer"))
        assert user.verified_phone_key is None
        if step == "start":
            assert user.phone != PHONE


def test_unconfigured_verifier_does_not_pretend_to_send(client):
    login(client)
    assert start(client).status_code == 503
    assert client.get("/api/auth/phone").json["available"] is False


def test_promotion_gating_is_optional_and_no_coupon_still_works(app):
    with app.app_context():
        buyer = db.session.scalar(select(User).where(User.seed_key == "buyer"))
        assert (
            quote_coupon(
                db.session, "WELCOME10", buyer.id, 2000, lock=False, now=utcnow()
            ).discount_cents
            == 200
        )
        app.config["COUPON_REQUIRE_VERIFIED_PHONE"] = True
        with pytest.raises(ValidationError, match="Verify your phone"):
            quote_coupon(db.session, "WELCOME10", buyer.id, 2000, lock=False, now=utcnow())
        assert (
            quote_coupon(db.session, None, buyer.id, 2000, lock=False, now=utcnow()).discount_cents
            == 0
        )


@pytest.mark.parametrize("pre_decline", [False, True], ids=["approve", "decline-then-approve"])
def test_same_verified_phone_cannot_redeem_across_accounts(app, client, verifier, pre_decline):
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    app.config["COUPON_REQUIRE_VERIFIED_PHONE"] = True
    login(client)
    assert start(client).status_code == 200
    assert check(client).status_code == 200
    with app.app_context():
        product = db.session.scalar(select(Product).where(Product.status == "Published"))
        product_id = product.id
        buyer = db.session.scalar(select(User).where(User.seed_key == "buyer"))
        other = User(
            full_name="Another account",
            email="phone-other@example.test",
            phone=PHONE,
            password_hash=buyer.password_hash,
            verified_phone_key=identity(PHONE),
        )
        db.session.add(other)
        db.session.commit()
        other_id = other.id
    if pre_decline:
        declined = client.post(
            "/api/checkout",
            json={
                "items": [{"product_id": product_id, "quantity": 1}],
                "coupon_code": "WELCOME10",
                "shipping_address": "Test street",
                "test_card_label": "TEST-DECLINE",
                "idempotency_key": "phone-declined-order-key",
            },
            headers=csrf(client),
        )
        assert declined.status_code == 201 and declined.json["order"]["status"] == "Failed"
        with app.app_context():
            assert db.session.scalar(select(CouponUse)) is None
            assert (
                quote_coupon(
                    db.session, "WELCOME10", other_id, 2000, lock=False, now=utcnow()
                ).discount_cents
                == 200
            )
    response = client.post(
        "/api/checkout",
        json={
            "items": [{"product_id": product_id, "quantity": 1}],
            "coupon_code": "WELCOME10",
            "shipping_address": "Test street",
            "test_card_label": "TEST-APPROVE",
            "idempotency_key": "phone-first-order-key",
        },
        headers=csrf(client),
    )
    assert response.status_code == 201, response.json
    with app.app_context():
        use = db.session.scalar(select(CouponUse))
        assert use.verified_phone_key == identity(PHONE)
        with pytest.raises(ConflictError, match="phone number"):
            quote_coupon(db.session, "WELCOME10", other_id, 2000, lock=False, now=utcnow())


@pytest.mark.parametrize(
    "override",
    [
        {"COUPON_REQUIRE_VERIFIED_PHONE": True},
        {"TWILIO_ACCOUNT_SID": SETTINGS["TWILIO_ACCOUNT_SID"]},
        {**SETTINGS, "PHONE_IDENTITY_HMAC_KEY": "short"},
        {**SETTINGS, "TWILIO_VERIFY_SERVICE_SID": "../../other"},
        {"COUPON_REQUIRE_VERIFIED_PHONE": "maybe"},
    ],
)
def test_configuration_fails_closed(override):
    with pytest.raises(RuntimeError):
        create_app(
            {"SECRET_KEY": "test-key" * 8, "SQLALCHEMY_DATABASE_URI": "sqlite://", **override}
        )


def test_fake_provider_cannot_be_enabled_outside_tests():
    with pytest.raises(RuntimeError, match="only allowed in tests"):
        create_app(
            {
                "SECRET_KEY": "test-key" * 8,
                "SQLALCHEMY_DATABASE_URI": "sqlite://",
                "PHONE_VERIFIER": object(),
            }
        )


def provider_result(**changes):
    return {
        "sid": SID,
        "service_sid": SETTINGS["TWILIO_VERIFY_SERVICE_SID"],
        "account_sid": SETTINGS["TWILIO_ACCOUNT_SID"],
        "channel": "sms",
        "to": PHONE,
        "status": "approved",
        **changes,
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"to": "+96170123457"},
        {"sid": "VE" + "b" * 32},
        {"service_sid": "VA" + "f" * 32},
        {"account_sid": "AC" + "f" * 32},
        {"channel": "email"},
    ],
)
def test_provider_bindings_are_checked(monkeypatch, changes):
    post = Mock(
        return_value=SimpleNamespace(status_code=200, json=lambda: provider_result(**changes))
    )
    monkeypatch.setattr("marketplace.phone.requests.post", post)
    provider = TwilioVerify(
        SETTINGS["TWILIO_ACCOUNT_SID"],
        SETTINGS["TWILIO_AUTH_TOKEN"],
        SETTINGS["TWILIO_VERIFY_SERVICE_SID"],
    )
    with pytest.raises(VerificationUnavailable):
        provider.check(PHONE, SID, "123456")
    assert post.call_args.kwargs["allow_redirects"] is False
    assert post.call_args.kwargs["data"] == {"VerificationSid": SID, "Code": "123456"}


def test_provider_network_failure_is_not_leaked(monkeypatch):
    monkeypatch.setattr(
        "marketplace.phone.requests.post",
        Mock(side_effect=requests.Timeout("sensitive provider detail")),
    )
    provider = TwilioVerify(
        SETTINGS["TWILIO_ACCOUNT_SID"],
        SETTINGS["TWILIO_AUTH_TOKEN"],
        SETTINGS["TWILIO_VERIFY_SERVICE_SID"],
    )
    with pytest.raises(VerificationUnavailable) as caught:
        provider.start(PHONE)
    assert str(caught.value) == ""


@pytest.mark.parametrize("app", [True], indirect=True)
def test_send_budget_survives_ip_rotation(app, client, verifier):
    login(client)
    for i in range(3):
        response = client.post(
            "/api/auth/phone/verification",
            json={"phone": PHONE, "current_password": DEMO_PASSWORD},
            headers=csrf(client),
            environ_overrides={"REMOTE_ADDR": f"192.0.2.{i + 1}"},
        )
        assert response.status_code == 200
    response = client.post(
        "/api/auth/phone/verification",
        json={"phone": PHONE, "current_password": DEMO_PASSWORD},
        headers=csrf(client),
        environ_overrides={"REMOTE_ADDR": "192.0.2.99"},
    )
    assert response.status_code == 429
    assert verifier.start.call_count == 3


@pytest.mark.parametrize("app", [True], indirect=True)
def test_code_budget_survives_ip_rotation(app, client, verifier):
    login(client)
    assert start(client).status_code == 200
    verifier.check.return_value = False
    for i in range(5):
        response = client.post(
            "/api/auth/phone/verification/check",
            json={"code": "000000"},
            headers=csrf(client),
            environ_overrides={"REMOTE_ADDR": f"192.0.2.{i + 1}"},
        )
        assert response.status_code == 422
    response = client.post(
        "/api/auth/phone/verification/check",
        json={"code": "123456"},
        headers=csrf(client),
        environ_overrides={"REMOTE_ADDR": "192.0.2.99"},
    )
    assert response.status_code == 429
    assert verifier.check.call_count == 5


def test_client_cannot_assert_verification(client, verifier):
    login(client)
    response = client.post(
        "/api/auth/phone/verification/check",
        json={"code": "123456", "approved": True, "phone": PHONE},
        headers=csrf(client),
    )
    assert response.status_code == 422
    verifier.check.assert_not_called()


def test_logout_revokes_pending_challenge(client, verifier):
    login(client)
    assert start(client).status_code == 200
    assert client.post("/api/auth/logout", json={}, headers=csrf(client)).status_code == 204
    login(client)
    assert check(client).status_code == 422
    verifier.check.assert_not_called()


def test_real_provider_adapter_success_and_expired_response(monkeypatch):
    provider = TwilioVerify(
        SETTINGS["TWILIO_ACCOUNT_SID"],
        SETTINGS["TWILIO_AUTH_TOKEN"],
        SETTINGS["TWILIO_VERIFY_SERVICE_SID"],
    )
    post = Mock(
        return_value=SimpleNamespace(
            status_code=201, json=lambda: provider_result(status="pending")
        )
    )
    monkeypatch.setattr("marketplace.phone.requests.post", post)
    assert provider.start(PHONE) == SID
    post.return_value = SimpleNamespace(status_code=200, json=lambda: provider_result())
    assert provider.check(PHONE, SID, "123456") is True
    post.return_value = SimpleNamespace(status_code=404)
    with pytest.raises(ValidationError):
        provider.check(PHONE, SID, "123456")
