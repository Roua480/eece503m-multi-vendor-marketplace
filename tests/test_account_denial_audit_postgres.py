"""Account final-denial audit after real PostgreSQL User lock waits (T07/T16)."""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from sqlalchemy import delete, event, select, text
from sqlalchemy.orm import Session

from marketplace import auth, create_app
from marketplace.models import User, db
from tests.account_denial_support import OPERATIONS, assert_denied, prepare, snapshot
from tests.test_product_api_postgres import wait_for_locks

pytestmark = pytest.mark.postgres


@pytest.fixture
def world(demo_hash):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated migrated PostgreSQL test database")
    assert url.startswith("postgresql+psycopg://")
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "account-audit-postgres-key-" * 3,
            "SQLALCHEMY_DATABASE_URI": url,
            "RATELIMIT_ENABLED": False,
        }
    )
    users = {}
    with app.app_context():
        for label in ("buyer", "admin", "unverified"):
            user = User(
                full_name="Account audit fixture",
                email=f"audit-{uuid.uuid4()}@example.test",
                phone="+96170123456",
                password_hash=demo_hash,
                is_buyer=label != "admin",
                is_admin=label == "admin",
                is_seller=label == "unverified",
                seller_verified=False,
            )
            db.session.add(user)
            db.session.flush()
            users[label] = user.id
        db.session.commit()
        engine = db.engine
    try:
        yield app, users, engine
    finally:
        with app.app_context():
            db.session.rollback()
            db.session.execute(delete(User).where(User.id.in_(list(users.values()))))
            db.session.commit()
            db.session.remove()
            db.engine.dispose()


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("change", ["version", "expiry"])
def test_postgres_account_lock_wait_has_one_final_correlated_denial(
    world, monkeypatch, operation, change
):
    app, users, engine = world
    case = prepare(app, app.test_client(), operation, users)
    expected = snapshot(engine, case.ids)
    ready, pids = Event(), []

    def observe(state):
        statement = state.statement
        if pids or not state.is_select or getattr(statement, "_for_update_arg", None) is None:
            return
        assert statement.column_descriptions[0]["entity"] is User
        state.session.execute(text("SET LOCAL statement_timeout = '10s'"))
        pids.append(state.session.scalar(text("SELECT pg_backend_pid()")))
        ready.set()

    with Session(engine) as blocker:
        actor = blocker.scalar(select(User).where(User.id == case.actor_id).with_for_update())
        if change == "version":
            actor.session_version += 1
            blocker.flush()
            expected[case.actor_id]["session_version"] += 1
        event.listen(Session, "do_orm_execute", observe)
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(case.invoke)
                try:
                    assert ready.wait(5), "request did not reach its real User lock"
                    wait_for_locks(engine, pids)
                    if change == "expiry":
                        monkeypatch.setattr(auth, "session_now", lambda: case.expires)
                finally:
                    blocker.commit()
                response = future.result(timeout=12)
        finally:
            event.remove(Session, "do_orm_execute", observe)
    assert_denied(case, response, expected, "session_invalid")
