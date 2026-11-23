"""Session lifecycle and account-aware credential throttling."""

import hashlib
import hmac
import time

from flask import current_app, jsonify, request, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import current_user, login_user, logout_user
from flask_wtf.csrf import generate_csrf
from sqlalchemy import select
from werkzeug.security import check_password_hash

from marketplace.audit import authorization_decision, emit
from marketplace.models import User, db
from marketplace.policy import authorize, protected
from shared.http import empty_json_body, error, valid_unicode_text


def session_now():
    return int(time.time())


def valid_session(user):
    issued = session.get("authenticated_at")
    version = session.get("session_version")
    return (
        user is not None
        and not user.suspended
        and type(version) is int
        and version == user.session_version
        and type(issued) is int
        and 0 <= session_now() - issued < current_app.config["AUTH_SESSION_MAX_AGE_SECONDS"]
    )


def authorize_account(user, action):
    """Audit an explicit session rejection, or use the central final decision.

    Each rejected path emits once: a bad session stops here, while central
    authorize owns later signed-identity/RBAC/session/ABAC rejection logging.
    """
    if not valid_session(user):
        authorization_decision(
            actor_id=user.id if user is not None else session.get("_user_id"),
            action=action,
            allowed=False,
            policy="account",
            reason="session_invalid",
            resource_type="User",
            resource_id=user.id if user is not None else None,
        )
        return False
    return authorize(user, action)


def load_user(user_id):
    user = db.session.get(User, user_id)
    return user if valid_session(user) else None


def start_session(user, version=None):
    """Called only after credential verification; ordinary requests never renew age."""
    session.clear()
    login_user(user, remember=False, fresh=True)
    session["session_version"] = user.session_version if version is None else version
    session["authenticated_at"] = session_now()


def _bucket(value):
    # Do not put email addresses or other raw login input in rate-limit storage.
    return hmac.new(current_app.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def login_account_key():
    if request.is_json:
        data = request.get_json(silent=True)
        email = data.get("email") if isinstance(data, dict) else None
    else:
        email = request.form.get("email")
    email = email.strip().lower() if valid_unicode_text(email) and len(email) <= 254 else ""
    return "login-account:" + _bucket(email)


def credential_action_key():
    return "credential-action:" + _bucket(current_user.get_id() or get_remote_address())


def user_json(user):
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "roles": sorted(user.roles),
        "seller_verified": user.seller_verified,
        "must_reset_credentials": user.must_reset_credentials,
    }


def register_auth(app):
    limiter = Limiter(key_func=get_remote_address, app=app, default_limits=[])
    app.extensions["team_limiter"] = limiter
    account_limit = limiter.shared_limit(
        "10 per 15 minutes", scope="login-account", key_func=login_account_key
    )
    app.extensions["login_account_limit"] = account_limit

    @app.get("/api/auth/csrf")
    @protected("auth.csrf")
    def csrf_token():
        return jsonify(csrf_token=generate_csrf())

    @app.post("/api/auth/login")
    @protected("auth.login")
    @limiter.limit("5 per minute")
    @account_limit
    def login():
        data = request.get_json()
        if not isinstance(data, dict) or set(data) != {"email", "password"}:
            return error("validation_error", "Provide email and password only.", 422)
        email, password = data["email"], data["password"]
        if (
            not valid_unicode_text(email)
            or not valid_unicode_text(password)
            or len(email) > 254
            or len(password) > 128
        ):
            return error("validation_error", "Invalid login input.", 422)
        user = db.session.scalar(select(User).where(User.email == email.strip().lower()))
        # Always run a real password hash comparison, including unknown accounts.
        stored = user.password_hash if user else app.config["DUMMY_PASSWORD_HASH"]
        valid = check_password_hash(stored, password)
        if user is None or not valid or user.suspended:
            emit("login_failed", actor_id=None, reason="invalid_credentials")
            return error("invalid_credentials", "Invalid email or password.", 401)
        start_session(user)
        emit("login_succeeded", actor_id=user.id)
        return jsonify(user=user_json(user))

    @app.post("/api/auth/logout")
    @protected("auth.logout")
    def logout():
        if not empty_json_body():
            return error("validation_error", "Logout takes no fields.", 422)
        # The existing schema has an account-wide version, so logout revokes all
        # sessions for this account, including copies of the browser's cookie.
        user = db.session.scalar(
            select(User)
            .where(User.id == current_user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not authorize_account(user, "auth.logout"):
            db.session.rollback()
            return error("forbidden", "This action is not permitted.", 403)
        actor_id = user.id
        user.session_version += 1
        db.session.commit()
        logout_user()
        session.clear()
        emit(
            "sessions_revoked",
            actor_id=actor_id,
            action="auth.logout",
            resource_type="User",
            resource_id=actor_id,
        )
        return "", 204

    @app.get("/api/auth/me")
    @protected("auth.me")
    def me():
        from flask_login import current_user

        return jsonify(user=user_json(current_user))

    # One cached dummy hash per process, not per failed login.
    from werkzeug.security import generate_password_hash

    app.config["DUMMY_PASSWORD_HASH"] = generate_password_hash("not-a-real-account-password")
