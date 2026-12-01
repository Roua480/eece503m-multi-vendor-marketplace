"""Account and Admin operations using fresh, locked database attributes."""

import re

from flask import current_app, jsonify, render_template, request
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from marketplace.audit import admin_operation, emit
from marketplace.auth import authorize_account, credential_action_key, start_session, user_json
from marketplace.models import User, db
from marketplace.policy import protected
from marketplace.seed import DEMO_PASSWORD
from marketplace.services.errors import AuthorizationDenied, ConflictError, ValidationError
from marketplace.signup_email import consume_code, issue_code
from shared.http import empty_json_body, error, valid_unicode_text


def body(fields):
    data = request.get_json()
    if not isinstance(data, dict) or set(data) != set(fields):
        raise ValidationError("Provide exactly the documented fields.")
    return data


def text(value, label, maximum, minimum=1, *, trim=True):
    if not valid_unicode_text(value):
        raise ValidationError(f"Invalid {label}.")
    value = value.strip() if trim else value
    if not minimum <= len(value) <= maximum or (trim and any(ord(c) < 32 for c in value)):
        raise ValidationError(f"Invalid {label}.")
    return value


def email(value):
    value = text(value, "email", 254).lower()
    if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValidationError("Invalid email.")
    return value


def locked_user(user_id):
    return db.session.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def actor(action):
    user = locked_user(current_user.id)
    if not authorize_account(user, action):
        raise AuthorizationDenied()
    return user


def refresh_session(user, version):
    # Preserve this operation's version if another change commits immediately after it.
    start_session(user, version)


def register_accounts(app):
    # Domain errors roll back any account mutation before returning a safe envelope.
    def handle(function):
        from functools import wraps

        @wraps(function)
        def wrapped(*args, **kwargs):
            try:
                return function(*args, **kwargs)
            except ValidationError as exc:
                db.session.rollback()
                return error("validation_error", str(exc), 422)
            except ConflictError as exc:
                db.session.rollback()
                return error("conflict", str(exc), 409)
            except AuthorizationDenied:
                db.session.rollback()
                return error("forbidden", "This action is not permitted.", 403)
            except IntegrityError:
                db.session.rollback()
                return error(
                    "conflict", "Account information conflicts with an existing account.", 409
                )

        return wrapped

    @app.get("/register")
    @protected("auth.register")
    def registration_page():
        return render_template(
            "register.html", verify_email=current_app.config["REQUIRE_SIGNUP_EMAIL"]
        )

    @app.post("/api/auth/register/code")
    @protected("auth.register")
    @app.extensions["team_limiter"].limit("80 per day", key_func=lambda: "signup-email-global")
    @handle
    def registration_code():
        if not current_app.config["REQUIRE_SIGNUP_EMAIL"]:
            return error("not_found", "Email verification is not enabled.", 404)
        status = issue_code(email(body({"email"})["email"]))
        if status == "cooldown":
            return error(
                "rate_limited",
                "Try again in a minute from the browser that requested the last code.",
                429,
            )
        if status == "unavailable":
            return error("email_unavailable", "Unable to send a code. Try again in a minute.", 503)
        return jsonify(verification_required=True), 202

    @app.post("/api/auth/register")
    @protected("auth.register")
    @app.extensions["team_limiter"].limit("10 per hour")
    @handle
    def registration():
        verify_email = current_app.config["REQUIRE_SIGNUP_EMAIL"]
        fields = {"full_name", "email", "phone", "password"}
        data = body(fields | {"code"} if verify_email else fields)
        full_name = text(data["full_name"], "name", 120)
        address = email(data["email"])
        phone = text(data["phone"], "phone", 32)
        password = text(data["password"], "password", 128, 12, trim=False)
        if verify_email:
            code = data["code"]
            if (
                not isinstance(code, str)
                or not re.fullmatch(r"[0-9]{6}", code)
                or not consume_code(address, code)
            ):
                return error(
                    "invalid_signup_code",
                    "Invalid or expired code. Request a new code if needed.",
                    422,
                )
        user = User(
            full_name=full_name,
            email=address,
            phone=phone,
            password_hash=generate_password_hash(password, method="scrypt"),
            is_buyer=True,
        )
        db.session.add(user)
        db.session.commit()
        if verify_email:
            start_session(user)
        emit("account_registered", actor_id=user.id, resource_type="User", resource_id=user.id)
        return jsonify(user=user_json(user)), 201

    @app.patch("/api/auth/password")
    @protected("auth.password")
    @app.extensions["team_limiter"].limit("5 per 15 minutes", key_func=credential_action_key)
    @handle
    def password_change():
        data = body({"current_password", "new_password"})
        old = text(data["current_password"], "current password", 128, trim=False)
        new = text(data["new_password"], "new password", 128, 12, trim=False)
        user = actor("auth.password")
        if not check_password_hash(user.password_hash, old):
            return error("invalid_credentials", "Invalid current password.", 401)
        if check_password_hash(user.password_hash, new):
            raise ConflictError("Choose a different password.")
        user.password_hash = generate_password_hash(new, method="scrypt")
        user.session_version += 1
        version = user.session_version
        db.session.commit()
        refresh_session(user, version)
        emit("password_changed", actor_id=user.id, resource_type="User", resource_id=user.id)
        return jsonify(user=user_json(user))

    @app.post("/api/seller/application")
    @protected("seller.apply")
    @handle
    def seller_application():
        data = body({"store_name"})
        store_name = text(data["store_name"], "store name", 120)
        user = actor("seller.apply")
        if user.is_seller:
            raise ConflictError("A seller application already exists.")
        user.store_name = store_name
        user.is_seller = True
        user.seller_verified = False
        db.session.commit()
        emit("seller_applied", actor_id=user.id, resource_type="User", resource_id=user.id)
        return jsonify(user=user_json(user))

    @app.post("/api/admin/bootstrap")
    @protected("admin.bootstrap")
    @app.extensions["team_limiter"].limit("5 per 15 minutes", key_func=credential_action_key)
    @handle
    def bootstrap():
        data = body({"current_password", "new_email", "new_password"})
        old = text(data["current_password"], "current password", 128, trim=False)
        new_email = email(data["new_email"])
        new_password = text(data["new_password"], "new password", 128, 12, trim=False)
        user = actor("admin.bootstrap")
        if not user.must_reset_credentials:
            raise ConflictError("Admin bootstrap is already complete.")
        if not check_password_hash(user.password_hash, old):
            return error("invalid_credentials", "Invalid current password.", 401)
        if (
            new_email in {"admin@demo.local", user.email}
            or new_password == DEMO_PASSWORD
            or check_password_hash(user.password_hash, new_password)
        ):
            raise ValidationError("Replace both the default email and password.")
        user.email = new_email
        user.password_hash = generate_password_hash(new_password, method="scrypt")
        user.must_reset_credentials = False
        user.session_version += 1
        version = user.session_version
        db.session.commit()
        refresh_session(user, version)
        admin_operation(actor_id=user.id, action="admin.bootstrap", target_user_id=user.id)
        return jsonify(user=user_json(user))

    def operation(action, user_id):
        # A single sorted lock order also handles two admins targeting each other.
        if not empty_json_body():
            raise ValidationError("This operation takes no fields.")
        actor_id = current_user.id
        users = {
            u.id: u
            for u in db.session.scalars(
                select(User)
                .where(User.id.in_(sorted({actor_id, user_id})))
                .order_by(User.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        }
        admin = users.get(actor_id)
        target = users.get(user_id)
        if not authorize_account(admin, action):
            raise AuthorizationDenied()
        if target is None:
            return error("not_found", "Account not found.", 404)
        if action == "admin.verify_seller":
            if not target.is_seller or target.suspended:
                raise ConflictError("Only an active seller can be verified.")
            target.seller_verified = True
        elif action == "admin.suspend":
            if target.id == actor_id:
                admin_operation(
                    actor_id=actor_id,
                    action=action,
                    target_user_id=target.id,
                    decision="deny",
                    reason="self_suspension",
                )
                raise ConflictError("An Admin cannot suspend their own account.")
            if not target.suspended:
                target.suspended = True
                target.session_version += 1
        else:
            target.suspended = False
        db.session.commit()
        admin_operation(actor_id=actor_id, action=action, target_user_id=target.id)
        return jsonify(user=user_json(target))

    for suffix, action in (
        ("sellers/<user_id>/verify", "admin.verify_seller"),
        ("accounts/<user_id>/suspend", "admin.suspend"),
        ("accounts/<user_id>/reactivate", "admin.reactivate"),
    ):

        def admin_view(user_id, action=action):
            return operation(action, user_id)

        app.add_url_rule(
            "/api/admin/" + suffix,
            endpoint=action,
            view_func=protected(action)(handle(admin_view)),
            methods=["POST"],
        )
