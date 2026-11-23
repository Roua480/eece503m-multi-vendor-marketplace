"""Exactly one final audit denial after the initial allow on real account handlers."""

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.orm import Session

from marketplace import auth
from marketplace.models import User, db
from tests.account_denial_support import OPERATIONS, assert_denied, prepare, snapshot


@pytest.fixture
def users(app):
    with app.app_context():
        return {user.seed_key: user.id for user in db.session.scalars(select(User))}


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("change", ["version", "suspension", "expiry"])
def test_locked_account_session_denials_are_audited_once(
    app, client, users, monkeypatch, operation, change
):
    case = prepare(app, client, operation, users)
    expected = snapshot(case.engine, case.ids)
    fired = False

    def after_gate(state):
        nonlocal fired, expected
        statement = state.statement
        if fired or not state.is_select or getattr(statement, "_for_update_arg", None) is None:
            return
        assert statement.column_descriptions[0]["entity"] is User
        fired = True
        if change == "expiry":
            monkeypatch.setattr(auth, "session_now", lambda: case.expires)
        else:
            with Session(case.engine) as writer:
                values = (
                    {"session_version": User.session_version + 1}
                    if change == "version"
                    else {"suspended": True}
                )
                writer.execute(update(User).where(User.id == case.actor_id).values(**values))
                writer.commit()
            expected = snapshot(case.engine, case.ids)

    event.listen(Session, "do_orm_execute", after_gate)
    try:
        response = case.invoke()
    finally:
        event.remove(Session, "do_orm_execute", after_gate)
    assert fired, "the real handler did not reach its account lock"
    assert_denied(case, response, expected, "session_invalid")


@pytest.mark.parametrize("operation", OPERATIONS)
def test_valid_locked_account_operations_remain_available(app, client, users, operation):
    case = prepare(app, client, operation, users)
    response = case.invoke()
    assert response.status_code == (204 if operation == "logout" else 200), response.json
    rows = [
        row
        for row in case.records
        if row.get("action") == case.action and row["event"] == "authorization"
    ]
    assert len(rows) == 2 and all(row["decision"] == "allow" for row in rows)


@pytest.mark.parametrize("operation", ["password", "verify", "logout"])
def test_expiry_between_explicit_and_central_checks_has_one_final_denial(
    app, client, users, monkeypatch, operation
):
    case = prepare(app, client, operation, users)
    expected = snapshot(case.engine, case.ids)
    original = auth.valid_session
    locked, advanced = False, False

    def on_lock(state):
        nonlocal locked
        if state.is_select and getattr(state.statement, "_for_update_arg", None) is not None:
            locked = True

    def crosses_boundary(user):
        nonlocal advanced
        valid = original(user)
        if locked and not advanced:
            advanced = True
            monkeypatch.setattr(auth, "session_now", lambda: case.expires)
        return valid

    monkeypatch.setattr(auth, "valid_session", crosses_boundary)
    event.listen(Session, "do_orm_execute", on_lock)
    try:
        response = case.invoke()
    finally:
        event.remove(Session, "do_orm_execute", on_lock)
    assert advanced
    assert_denied(case, response, expected, "session_invalid")
