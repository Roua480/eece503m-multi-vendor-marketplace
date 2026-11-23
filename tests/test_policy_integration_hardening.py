"""Section 2 configuration and fail-closed audit regressions (T05/T16/T25)."""

import json
from types import SimpleNamespace

import pytest

from marketplace import create_app
from marketplace.policy import protected
from tests.conftest import csrf, login


@pytest.mark.parametrize(
    "document",
    [
        "version: 2\nversion: 1\nactions:\n  catalog.browse: {roles: [Visitor], policies: []}\n",
        "version: 1\nactions:\n  catalog.browse: {roles: [], policies: []}\n"
        "  catalog.browse: {roles: [Visitor], policies: []}\n",
        "version: 1\nactions:\n  catalog.browse: {roles: [], roles: [Visitor], policies: []}\n",
        "version: 1\nactions:\n  product.view: {roles: [Visitor], policies: [P1], policies: []}\n",
    ],
)
def test_duplicate_yaml_keys_refuse_startup_without_echoing_values(tmp_path, document):
    config = tmp_path / "authorization.yaml"
    config.write_text(document, encoding="utf-8")
    with pytest.raises(ValueError, match="authorization configuration"):
        create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "section2-config-test-" * 3,
                "SQLALCHEMY_DATABASE_URI": "sqlite://",
                "AUTHORIZATION_CONFIG": str(config),
            }
        )


@pytest.fixture
def records(app):
    rows = []

    class Recorder:
        def info(self, value):
            rows.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    return rows


@pytest.mark.parametrize("broken", ["missing_id", "invalid_id", "too_many", "raising_id"])
def test_broken_context_still_denies_and_audits_without_metadata_failure(
    app, client, records, broken
):
    class BrokenResource:
        @property
        def id(self):
            raise RuntimeError("PRIVATE-CONTEXT-ERROR")

    products = {
        "missing_id": [SimpleNamespace()],
        "invalid_id": [SimpleNamespace(id={"password": "PRIVATE-CONTEXT-ERROR"})],
        "too_many": [SimpleNamespace(id=f"id-{n}") for n in range(101)],
        "raising_id": [BrokenResource()],
    }[broken]

    @app.post("/section2-test-only/broken-context")
    @protected("checkout.create", lambda: {"products": products})
    def unreachable():
        pytest.fail("A broken policy context must not reach business logic")

    login(client)
    response = client.post("/section2-test-only/broken-context", json={}, headers=csrf(client))
    assert response.status_code == 403
    assert response.json["error"]["details"]["payment_attempted"] is False
    row = next(r for r in reversed(records) if r.get("action") == "checkout.create")
    assert row["decision"] == "deny" and row["policy"] == "P3"
    assert row["reason"] == "policy_error"
    assert row["resource_id"] is None and "resource_ids" not in row
    assert "PRIVATE-CONTEXT-ERROR" not in json.dumps(records) + response.text


def test_loader_validation_error_cannot_expose_internal_exception_text(app, client, records):
    from marketplace.services.errors import ValidationError

    def broken_loader():
        raise ValidationError("PRIVATE-LOADER-DETAIL")

    @app.post("/section2-test-only/broken-loader")
    @protected("checkout.create", broken_loader)
    def unreachable():
        pytest.fail("A failed context loader must not reach business logic")

    login(client)
    response = client.post("/section2-test-only/broken-loader", json={}, headers=csrf(client))
    assert response.status_code == 422
    assert response.json["error"]["details"]["payment_attempted"] is False
    assert records[-1]["reason"] == "invalid_context"
    assert "PRIVATE-LOADER-DETAIL" not in json.dumps(records) + response.text


@pytest.mark.parametrize("change", ["expired", "version", "identity"])
def test_http_recheck_binds_session_to_fresh_actor_and_audits_denial(
    app, client, records, monkeypatch, change
):
    from flask import session

    from marketplace.models import User, db
    from marketplace.policy import authorize

    @app.get("/section2-test-only/recheck")
    @protected("auth.me")
    def recheck():
        actor = db.session.get(User, session["_user_id"])
        if change == "expired":
            monkeypatch.setattr(
                "marketplace.auth.session_now",
                lambda: session["authenticated_at"] + app.config["AUTH_SESSION_MAX_AGE_SECONDS"],
            )
        elif change == "version":
            actor.session_version += 1  # Refreshed-row equivalent; never committed.
        else:
            actor = db.session.scalar(db.select(User).where(User.seed_key == "seller"))
        decision = authorize(actor, "auth.me")
        assert db.session().in_transaction()  # The policy never commits or rolls back.
        return {"allowed": decision.allowed}, 200 if decision else 403

    login(client)
    response = client.get("/section2-test-only/recheck")
    assert response.status_code == 403 and not response.json["allowed"]
    assert records[-1]["policy"] == "account" and records[-1]["reason"] == "session_invalid"
    assert records[-1]["decision"] == "deny"
