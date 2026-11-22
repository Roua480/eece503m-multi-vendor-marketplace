"""Inventory behavior on SQLite and, when configured, a dedicated migrated PostgreSQL DB."""

import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from sqlalchemy import create_engine, delete, event, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from marketplace.models import Product, User, db
from marketplace.services.errors import ConflictError, ValidationError
from marketplace.services.inventory import decrement_stock, load_checkout_products


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)])
def inventory_db(request, tmp_path):
    if request.param == "postgres":
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("Set TEST_DATABASE_URL to a dedicated migrated PostgreSQL test database")
        assert url.startswith("postgresql+psycopg://")
    else:
        url = f"sqlite:///{(tmp_path / 'inventory.db').as_posix()}"
    engine = create_engine(url)
    if request.param == "sqlite":
        db.metadata.create_all(engine)
    seller_id = str(uuid.uuid4())
    product_ids = sorted(str(uuid.uuid4()) for _ in range(3))
    with Session(engine) as session:
        session.add(
            User(
                id=seller_id,
                full_name="Inventory Test",
                email=f"{seller_id}@test.local",
                phone="123",
                password_hash="unused",
                is_seller=True,
            )
        )
        session.flush()
        session.add_all(
            Product(
                id=pid,
                seller_id=seller_id,
                name="Inventory fixture",
                description="",
                price_cents=125,
                stock=5,
                status="Draft" if i == 2 else "Published",
            )
            for i, pid in enumerate(product_ids)
        )
        session.commit()
    try:
        yield engine, product_ids
    finally:
        with Session(engine) as session:
            session.execute(delete(Product).where(Product.id.in_(product_ids)))
            session.execute(delete(User).where(User.id == seller_id))
            session.commit()
        engine.dispose()


def items(*ids, quantity=1):
    return [{"product_id": pid, "quantity": quantity} for pid in ids]


@pytest.mark.parametrize("lock", [False, True])
def test_load_returns_session_rows_sorted_without_changing_stock(inventory_db, lock):
    engine, ids = inventory_db
    with Session(engine) as session:
        products = load_checkout_products(session, items(*reversed(ids[:2])), lock=lock)
        assert [p.id for p in products] == ids[:2]
        assert all(session.get(Product, p.id) is p and p.stock == 5 for p in products)


@pytest.mark.parametrize("case", ["missing", "draft", "stock", "sql_payload"])
def test_load_rejects_unavailable_products_and_insufficient_stock(inventory_db, case):
    engine, ids = inventory_db
    pid = str(uuid.uuid4()) if case == "missing" else ids[2] if case == "draft" else ids[0]
    if case == "sql_payload":
        pid = "' OR 1=1; DROP TABLE products; --"
    with Session(engine) as session:
        with pytest.raises(ConflictError if case == "stock" else ValidationError):
            load_checkout_products(
                session, items(pid, quantity=6 if case == "stock" else 1), lock=True
            )
        assert session.in_transaction()  # The helper did not end the caller's transaction.
        assert session.get(Product, ids[0]).stock == 5


def test_decrement_once_and_caller_rollback_restores_all_rows(inventory_db):
    engine, ids = inventory_db
    with Session(engine) as session:
        products = load_checkout_products(session, items(*ids[:2], quantity=2), lock=True)
        transaction = session.get_transaction()
        decrement_stock(session, products, items(*ids[:2], quantity=2))
        session.flush()
        assert session.get_transaction() is transaction
        for product in products:
            session.refresh(product)
            assert product.stock == 3
        session.rollback()
        assert [session.get(Product, pid).stock for pid in ids[:2]] == [5, 5]


def test_caller_commit_persists_exactly_one_decrement(inventory_db):
    engine, ids = inventory_db
    with Session(engine) as session:
        products = load_checkout_products(session, items(ids[0], quantity=5), lock=True)
        decrement_stock(session, products, items(ids[0], quantity=5))
        session.commit()
    with Session(engine) as session:
        assert session.get(Product, ids[0]).stock == 0


def test_conditional_failure_leaves_partial_work_for_caller_rollback(inventory_db):
    engine, ids = inventory_db
    with Session(engine) as session:
        products = load_checkout_products(session, items(*ids[:2]), lock=True)
        session.execute(update(Product).where(Product.id == ids[1]).values(stock=0))
        with pytest.raises(ConflictError):
            decrement_stock(session, products, items(*ids[:2]))
        assert session.in_transaction()
        assert session.get(Product, ids[0]).stock == 4
        session.rollback()
        assert [session.get(Product, pid).stock for pid in ids[:2]] == [5, 5]


@pytest.mark.parametrize("field,value", [("stock", 0), ("status", "Draft"), ("price_cents", 999)])
def test_locked_read_refreshes_stale_identity_map(inventory_db, field, value):
    engine, ids = inventory_db
    with Session(engine, expire_on_commit=False) as session:
        stale = session.get(Product, ids[0])
        session.commit()  # Retain the ORM object but release the read transaction.
        with Session(engine) as writer:
            writer.execute(update(Product).where(Product.id == ids[0]).values({field: value}))
            writer.commit()
        if field == "price_cents":
            assert load_checkout_products(session, items(ids[0]), lock=True)[0] is stale
            assert stale.price_cents == value
        else:
            with pytest.raises(ConflictError if field == "stock" else ValidationError):
                load_checkout_products(session, items(ids[0]), lock=True)
            assert getattr(stale, field) == value


@pytest.mark.parametrize("quantity", [True, False, 0, -1, 1.5, 1_000_001])
def test_invalid_quantities_cannot_increase_or_consume_stock(inventory_db, quantity):
    engine, ids = inventory_db
    with Session(engine) as session:
        product = session.get(Product, ids[0])
        with pytest.raises(ValidationError):
            decrement_stock(session, [product], items(ids[0], quantity=quantity))
        assert product.stock == 5


def test_duplicate_or_mismatched_lines_are_refused_before_writes(inventory_db):
    engine, ids = inventory_db
    with Session(engine) as session:
        product = session.get(Product, ids[0])
        for products, requested in [
            ([product], items(ids[0], ids[0])),
            ([product, product], items(ids[0])),
            ([product], items(ids[1])),
        ]:
            with pytest.raises(ValidationError):
                decrement_stock(session, products, requested)
        assert product.stock == 5


def test_locked_select_uses_database_order_and_for_update(inventory_db):
    engine, ids = inventory_db
    statements = []

    def capture(state):
        if state.is_select:
            statements.append(state.statement)

    with Session(engine) as session:
        event.listen(session, "do_orm_execute", capture)
        load_checkout_products(session, items(*reversed(ids[:2])), lock=True)
    sql = str(statements[0].compile(dialect=postgresql.dialect()))
    assert "ORDER BY products.id FOR UPDATE" in sql
    assert statements[0].get_execution_options()["populate_existing"] is True


@pytest.mark.postgres
@pytest.mark.parametrize("inventory_db", ["postgres"], indirect=True)
@pytest.mark.parametrize("locked_load", [True, False])
def test_competing_decrements_wait_and_cannot_oversell(inventory_db, locked_load):
    """Observe the loser's actual PG lock wait before committing the winning decrement.

    The unlocked variant deliberately uses a stale precheck to exercise the SQL bound.
    No gateway fake participates in this service-level concurrency test.
    """
    engine, ids = inventory_db
    requested = items(ids[0], quantity=5)
    ready = Event()
    worker_pid = []

    def compete():
        with Session(engine) as rival:
            rival.execute(text("SET LOCAL statement_timeout = '10s'"))
            worker_pid.append(rival.scalar(text("SELECT pg_backend_pid()")))
            stale = None if locked_load else load_checkout_products(rival, requested, lock=False)
            ready.set()
            try:
                products = (
                    load_checkout_products(rival, requested, lock=True) if locked_load else stale
                )
                decrement_stock(rival, products, requested)
                rival.commit()
                return "committed"
            except ConflictError:
                rival.rollback()
                return "conflict"

    with Session(engine) as winner, ThreadPoolExecutor(max_workers=1) as pool:
        products = load_checkout_products(winner, requested, lock=True)
        future = pool.submit(compete)
        try:
            assert ready.wait(5), "rival did not reach the competing operation"
            deadline = time.monotonic() + 5
            blocked = False
            with engine.connect() as observer:
                while time.monotonic() < deadline:
                    blocked = observer.scalar(
                        text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"),
                        {"pid": worker_pid[0]},
                    )
                    if blocked:
                        break
                    time.sleep(0.02)
            assert blocked, "the competing operation never waited on the winning row lock"
            decrement_stock(winner, products, requested)
            winner.commit()
        finally:
            winner.rollback()  # Always release the lock, including assertion failures.
        assert future.result(timeout=12) == "conflict"
    with Session(engine) as session:
        assert session.get(Product, ids[0]).stock == 0


@pytest.mark.postgres
@pytest.mark.parametrize("inventory_db", ["postgres"], indirect=True)
def test_overlapping_products_in_opposite_input_orders_complete_without_deadlock(inventory_db):
    """Both requests must be waiting in PostgreSQL before the gate lock is released."""
    engine, ids = inventory_db
    start = Barrier(3, timeout=5)
    worker_pids = {}
    requests = [items(*ids[:2], quantity=1), items(*reversed(ids[:2]), quantity=2)]

    def purchase(index):
        with Session(engine) as session:
            session.execute(text("SET LOCAL statement_timeout = '10s'"))
            worker_pids[index] = session.scalar(text("SELECT pg_backend_pid()"))
            start.wait()
            products = load_checkout_products(session, requests[index], lock=True)
            assert [product.id for product in products] == ids[:2]
            decrement_stock(session, products, requests[index])
            session.commit()  # The caller owns transaction completion.
            return "committed"

    with Session(engine) as gate, ThreadPoolExecutor(max_workers=2) as pool:
        # Hold the first shared row so neither request can finish serially before
        # its competitor starts. Each worker still locks its own full product set.
        load_checkout_products(gate, items(ids[0]), lock=True)
        futures = [pool.submit(purchase, index) for index in range(2)]
        try:
            start.wait()
            deadline = time.monotonic() + 5
            waiting = set()
            with engine.connect() as observer:
                while time.monotonic() < deadline:
                    waiting = {
                        index
                        for index, pid in worker_pids.items()
                        if observer.scalar(
                            text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"), {"pid": pid}
                        )
                    }
                    if waiting == {0, 1}:
                        break
                    time.sleep(0.02)
            assert waiting == {0, 1}, "both multi-product requests must overlap in a live lock wait"
        finally:
            gate.rollback()  # Release even on synchronization/assertion failure.
        assert [future.result(timeout=12) for future in futures] == ["committed", "committed"]
    with Session(engine) as session:
        assert {pid: session.get(Product, pid).stock for pid in ids} == {
            ids[0]: 2,
            ids[1]: 2,
            ids[2]: 5,
        }
