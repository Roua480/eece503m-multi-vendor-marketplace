"""Working session foundation. Joud owns further account/admin features."""

from flask import jsonify, request, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import login_user, logout_user
from flask_wtf.csrf import generate_csrf
from sqlalchemy import select
from werkzeug.security import check_password_hash

from marketplace.audit import emit
from marketplace.models import User, db
from marketplace.policy import protected
from shared.http import error


def load_user(user_id):
    user = db.session.get(User, user_id)
    if user is None or user.suspended or session.get("session_version") != user.session_version:
        return None
    return user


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

    @app.get("/api/auth/csrf")
    @protected("auth.csrf")
    def csrf_token():
        return jsonify(csrf_token=generate_csrf())

    @app.post("/api/auth/login")
    @protected("auth.login")
    @limiter.limit("5 per minute")
    def login():
        data = request.get_json()
        if not isinstance(data, dict) or set(data) != {"email", "password"}:
            return error("validation_error", "Provide email and password only.", 422)
        email, password = data["email"], data["password"]
        if (
            not isinstance(email, str)
            or not isinstance(password, str)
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
        session.clear()
        login_user(user, remember=False, fresh=True)
        session["session_version"] = user.session_version
        emit("login_succeeded", actor_id=user.id)
        return jsonify(user=user_json(user))

    @app.post("/api/auth/logout")
    @protected("auth.logout")
    def logout():
        logout_user()
        session.clear()
        return "", 204

    @app.get("/api/auth/me")
    @protected("auth.me")
    def me():
        from flask_login import current_user

        return jsonify(user=user_json(current_user))

    # One cached dummy hash per process, not per failed login.
    from werkzeug.security import generate_password_hash

    app.config["DUMMY_PASSWORD_HASH"] = generate_password_hash("not-a-real-account-password")
