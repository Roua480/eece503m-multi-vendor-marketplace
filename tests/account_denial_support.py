"""Synthetic account cases shared by HTTP and real PostgreSQL denial-audit tests."""

import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

from sqlalchemy.orm import Session

from marketplace.models import User, db
from marketplace.seed import DEMO_PASSWORD
from shared.identifiers import utcnow
from tests.conftest import csrf
from tests.test_accounts import NEW_PASSWORD

OPERATIONS = (
    "password",
    "application",
    "bootstrap",
    "verify",
    "suspend",
    "reactivate",
    "logout",
    "phone_start",
    "phone_check",
)
FIELDS = (
    "email",
    "password_hash",
    "phone",
    "store_name",
    "is_buyer",
    "is_seller",
    "is_admin",
    "is_finance",
    "seller_verified",
    "suspended",
    "must_reset_credentials",
    "session_version",
    "verified_phone_key",
    "phone_verification_sid",
    "phone_verification_expires_at",
    "phone_verification_version",
)


def snapshot(engine, ids):
    with Session(engine) as reader:
        result = {}
        for uid in ids:
            user = reader.get(User, uid)
            result[uid] = {field: getattr(user, field) for field in FIELDS}
        return result


def prepare(app, client, operation, users):
    is_admin = operation in {"bootstrap", "verify", "suspend", "reactivate"}
    actor_id = users["admin"] if is_admin else users["buyer"]
    target_id = users["unverified"] if operation == "verify" else users["buyer"]
    phone = "+96170123456"
    verifier = SimpleNamespace(
        start=Mock(return_value="VE" + "a" * 32), check=Mock(return_value=True)
    )
    app.config["PHONE_IDENTITY_HMAC_KEY"] = "audit-test-phone-key-" * 3
    app.extensions["phone_verifier"] = verifier  # Test-only: no real SMS.
    with app.app_context():
        actor = db.session.get(User, actor_id)
        actor.must_reset_credentials = operation == "bootstrap"
        actor.phone = phone
        if operation == "phone_check":
            actor.phone_verification_sid = "VE" + "a" * 32
            actor.phone_verification_expires_at = utcnow() + timedelta(minutes=5)
            actor.phone_verification_version = actor.session_version
        if operation == "reactivate":
            db.session.get(User, target_id).suspended = True
        email = actor.email
        db.session.commit()
        engine = db.engine
    response = client.post(
        "/api/auth/login", json={"email": email, "password": DEMO_PASSWORD}, headers=csrf(client)
    )
    assert response.status_code == 200, response.json
    headers = csrf(client)
    requests = {
        "password": (
            "PATCH",
            "/api/auth/password",
            "auth.password",
            {"current_password": DEMO_PASSWORD, "new_password": NEW_PASSWORD},
        ),
        "application": (
            "POST",
            "/api/seller/application",
            "seller.apply",
            {"store_name": "Audit Store"},
        ),
        "bootstrap": (
            "POST",
            "/api/admin/bootstrap",
            "admin.bootstrap",
            {
                "current_password": DEMO_PASSWORD,
                "new_email": "new-" + email,
                "new_password": NEW_PASSWORD,
            },
        ),
        "verify": ("POST", f"/api/admin/sellers/{target_id}/verify", "admin.verify_seller", {}),
        "suspend": ("POST", f"/api/admin/accounts/{target_id}/suspend", "admin.suspend", {}),
        "reactivate": (
            "POST",
            f"/api/admin/accounts/{target_id}/reactivate",
            "admin.reactivate",
            {},
        ),
        "logout": ("POST", "/api/auth/logout", "auth.logout", {}),
        "phone_start": (
            "POST",
            "/api/auth/phone/verification",
            "auth.phone",
            {"phone": phone, "current_password": DEMO_PASSWORD},
        ),
        "phone_check": (
            "POST",
            "/api/auth/phone/verification/check",
            "auth.phone",
            {"code": "123456"},
        ),
    }
    method, path, action, payload = requests[operation]
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    with client.session_transaction() as signed:
        expires = signed["authenticated_at"] + app.config["AUTH_SESSION_MAX_AGE_SECONDS"]
    return SimpleNamespace(
        actor_id=actor_id,
        target_id=target_id,
        engine=engine,
        ids=list(users.values()),
        records=records,
        action=action,
        expires=expires,
        verifier=verifier,
        invoke=lambda: client.open(path, method=method, json=payload, headers=headers),
    )


def assert_denied(case, response, expected, reason):
    assert response.status_code == 403, response.json
    rows = [
        row
        for row in case.records
        if row.get("event") == "authorization" and row.get("action") == case.action
    ]
    assert rows[0]["decision"] == "allow", rows
    denials = [row for row in rows if row["decision"] == "deny"]
    assert len(denials) == 1, rows
    denial = denials[0]
    assert (denial["policy"], denial["reason"]) == ("account", reason)
    assert denial["actor_id"] == case.actor_id
    assert (
        denial["request_id"]
        == response.json["error"]["request_id"]
        == response.headers["X-Request-ID"]
    )
    assert rows[-1] == denial
    assert not [row for row in case.records if row.get("event") != "authorization"]
    assert snapshot(case.engine, case.ids) == expected
    case.verifier.start.assert_not_called()
    case.verifier.check.assert_not_called()
    serialized = json.dumps(case.records)
    for private in (DEMO_PASSWORD, NEW_PASSWORD, "+96170123456", "123456", "Audit Store"):
        assert json.dumps(private) not in serialized
