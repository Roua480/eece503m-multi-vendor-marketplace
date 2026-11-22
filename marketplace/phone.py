"""Server-verified SMS challenges and stable, pseudonymous promotion identity.

No OTP is stored locally or returned by these routes. Verification is not proof
of a unique human: multiple SIMs and recycled numbers remain limitations.
"""

import hashlib
import hmac
import os
import re
from datetime import UTC, timedelta

import requests
from flask import current_app, jsonify, request
from flask_login import current_user
from werkzeug.security import check_password_hash

from marketplace.audit import emit
from marketplace.auth import credential_action_key, start_session
from marketplace.models import User, db
from marketplace.policy import protected
from marketplace.services.errors import ValidationError
from shared.http import error
from shared.identifiers import utcnow

PHONE = re.compile(r"\+[1-9][0-9]{7,14}\Z", re.ASCII)
SID = re.compile(r"VE[0-9a-fA-F]{32}\Z", re.ASCII)
ENV_KEYS = (
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_VERIFY_SERVICE_SID",
    "PHONE_IDENTITY_HMAC_KEY",
)


class VerificationUnavailable(Exception):
    """Safe provider failure; never include credentials or provider response text."""


class TwilioVerify:
    def __init__(self, account, token, service):
        self.account, self.token, self.service = account, token, service

    def call(self, resource, data):
        try:
            response = requests.post(
                f"https://verify.twilio.com/v2/Services/{self.service}/{resource}",
                data=data,
                auth=(self.account, self.token),
                timeout=(3, 8),
                allow_redirects=False,
            )
            if response.status_code == 404 and resource == "VerificationCheck":
                raise ValidationError("The code is invalid or expired.")
            if response.status_code not in (200, 201):
                raise VerificationUnavailable()
            result = response.json()
            if not isinstance(result, dict):
                raise VerificationUnavailable()
            if (
                result.get("service_sid") != self.service
                or result.get("account_sid") != self.account
                or result.get("channel") != "sms"
                or not SID.fullmatch(str(result.get("sid", "")))
            ):
                raise VerificationUnavailable()
            return result
        except requests.RequestException:
            raise VerificationUnavailable() from None

    def start(self, phone):
        result = self.call("Verifications", {"To": phone, "Channel": "sms"})
        if result.get("status") != "pending" or result.get("to") != phone:
            raise VerificationUnavailable()
        return result["sid"]

    def check(self, phone, sid, code):
        result = self.call("VerificationCheck", {"VerificationSid": sid, "Code": code})
        if result.get("to") != phone or result["sid"] != sid:
            raise VerificationUnavailable()
        return result.get("status") == "approved"


def configure_phone(app):
    for name in ENV_KEYS:
        app.config.setdefault(name, os.environ.get(name))
    flag = app.config.setdefault(
        "COUPON_REQUIRE_VERIFIED_PHONE", os.environ.get("COUPON_REQUIRE_VERIFIED_PHONE", "false")
    )
    if isinstance(flag, str) and flag.lower() in {"true", "false"}:
        flag = flag.lower() == "true"
    if type(flag) is not bool:
        raise RuntimeError("COUPON_REQUIRE_VERIFIED_PHONE must be true or false")
    app.config["COUPON_REQUIRE_VERIFIED_PHONE"] = flag
    configured = [app.config.get(name) for name in ENV_KEYS]
    if any(configured) and not all(configured):
        raise RuntimeError("SMS verification requires all four phone provider settings")
    if flag and not all(configured):
        raise RuntimeError("Verified-phone promotions require SMS provider configuration")
    if "PHONE_VERIFIER" in app.config and not app.testing:
        raise RuntimeError("A fake phone verifier is only allowed in tests")
    if not all(configured):
        return
    account, token, service, key = configured
    if (
        not re.fullmatch(r"AC[0-9a-fA-F]{32}", account)
        or not re.fullmatch(r"VA[0-9a-fA-F]{32}", service)
        or len(token) < 32
        or len(key) < 32
        or key
        in {
            app.secret_key,
            token,
            app.config.get("PAYMENT_SIGNING_KEY"),
            app.config.get("GATEWAY_API_TOKEN"),
        }
    ):
        raise RuntimeError("Invalid or reused SMS verification configuration")
    app.extensions["phone_verifier"] = app.config.get("PHONE_VERIFIER") or TwilioVerify(
        account, token, service
    )


def identity(phone):
    return hmac.new(
        current_app.config["PHONE_IDENTITY_HMAC_KEY"].encode(), phone.encode(), hashlib.sha256
    ).hexdigest()


def promotion_phone_key(session, buyer_id):
    if not current_app.config["COUPON_REQUIRE_VERIFIED_PHONE"]:
        return None
    user = session.get(User, buyer_id)
    if (
        user is None
        or not PHONE.fullmatch(user.phone)
        or not user.verified_phone_key
        or not hmac.compare_digest(user.verified_phone_key, identity(user.phone))
    ):
        raise ValidationError("Verify your phone number before using a coupon.")
    return user.verified_phone_key


def register_phone(app):
    from marketplace.accounts import actor, body, text

    limiter = app.extensions["team_limiter"]

    def phone_bucket():
        user = db.session.get(User, current_user.id)
        if app.config.get("PHONE_IDENTITY_HMAC_KEY") and user and PHONE.fullmatch(user.phone):
            return "sms-phone:" + identity(user.phone)
        return credential_action_key()

    def destination_bucket():
        data = request.get_json(silent=True)
        phone = data.get("phone") if isinstance(data, dict) else None
        if (
            isinstance(phone, str)
            and PHONE.fullmatch(phone)
            and app.config.get("PHONE_IDENTITY_HMAC_KEY")
        ):
            return "sms-destination:" + identity(phone)
        return credential_action_key()

    def handle(function):
        from functools import wraps

        @wraps(function)
        def wrapped():
            from marketplace.services.errors import AuthorizationDenied

            try:
                if "phone_verifier" not in app.extensions:
                    raise VerificationUnavailable()
                return function()
            except ValidationError as exc:
                db.session.rollback()
                return error("validation_error", str(exc), 422)
            except AuthorizationDenied:
                db.session.rollback()
                return error("forbidden", "This action is not permitted.", 403)
            except VerificationUnavailable:
                db.session.rollback()
                return error(
                    "verification_unavailable",
                    "Phone verification is temporarily unavailable.",
                    503,
                )

        return wrapped

    @app.get("/api/auth/phone")
    @protected("auth.phone")
    def phone_status():
        user = db.session.get(User, current_user.id)
        return jsonify(
            phone=user.phone,
            verified=bool(user.verified_phone_key),
            available="phone_verifier" in app.extensions,
            required_for_coupons=app.config["COUPON_REQUIRE_VERIFIED_PHONE"],
        )

    @app.post("/api/auth/phone/verification")
    @protected("auth.phone")
    @limiter.limit("10 per hour")
    @limiter.limit("3 per hour", key_func=credential_action_key)
    @limiter.limit("5 per hour", key_func=destination_bucket)
    @handle
    def phone_start():
        data = body({"current_password", "phone"})
        phone = data["phone"]
        password = text(data["current_password"], "current password", 128, trim=False)
        if not isinstance(phone, str) or not PHONE.fullmatch(phone):
            raise ValidationError("Use an international phone number, for example +96170123456.")
        user = actor("auth.phone")
        if not check_password_hash(user.password_hash, password):
            return error("invalid_credentials", "Invalid current password.", 401)
        sid = app.extensions["phone_verifier"].start(phone)
        if not isinstance(sid, str) or not SID.fullmatch(sid):
            raise VerificationUnavailable()
        changed = user.phone != phone
        if changed:
            user.phone = phone
            user.verified_phone_key = None
            user.session_version += 1
        user.phone_verification_sid = sid
        user.phone_verification_expires_at = utcnow() + timedelta(minutes=10)
        user.phone_verification_version = user.session_version
        version = user.session_version
        db.session.commit()
        if changed:
            start_session(user, version)
        emit(
            "phone_verification_started",
            actor_id=user.id,
            resource_type="User",
            resource_id=user.id,
        )
        return jsonify(status="pending")

    @app.post("/api/auth/phone/verification/check")
    @protected("auth.phone")
    @limiter.limit("20 per 10 minutes")
    @limiter.limit("5 per 10 minutes", key_func=credential_action_key)
    @limiter.limit("10 per 10 minutes", key_func=phone_bucket)
    @handle
    def phone_check():
        data = body({"code"})
        code = data["code"]
        if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
            raise ValidationError("Enter the six-digit code.")
        user = actor("auth.phone")
        expiry = user.phone_verification_expires_at
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=UTC)
        if (
            not user.phone_verification_sid
            or expiry is None
            or expiry <= utcnow()
            or user.phone_verification_version != user.session_version
        ):
            raise ValidationError("The code is invalid or expired. Request a new code.")
        if not app.extensions["phone_verifier"].check(
            user.phone, user.phone_verification_sid, code
        ):
            raise ValidationError("The code is invalid or expired.")
        user.verified_phone_key = identity(user.phone)
        user.phone_verification_sid = None
        user.phone_verification_expires_at = None
        user.phone_verification_version = None
        db.session.commit()
        emit("phone_verified", actor_id=user.id, resource_type="User", resource_id=user.id)
        return jsonify(status="verified")
