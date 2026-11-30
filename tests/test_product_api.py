"""Real Seller product handlers through the policy/session/CSRF stack (SQLite)."""

import json
import uuid

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from marketplace import product_routes
from marketplace.models import OrderItem, Product, User, db
from tests import checkout_fakes
from tests.conftest import csrf, login

BASE = "/api/seller/products"
DEFINITION = {"name": "New product", "description": "Description", "price_cents": 125, "stock": 5}
PRODUCT_FIELDS = {
    "id",
    "seller_id",
    "name",
    "description",
    "price_cents",
    "stock",
    "status",
    "currency",
    "image_url",
}
OPERATIONS = [("GET", ""), ("POST", ""), ("PATCH", "/{id}"), ("POST", "/{id}/publish")]


@pytest.fixture
def ids(app):
    with app.app_context():
        result = {u.seed_key: u.id for u in db.session.scalars(select(User))}
        result.update({p.name: p.id for p in db.session.scalars(select(Product))})
        draft = Product(
            seller_id=result["seller"],
            name="Seller draft",
            description="",
            price_cents=1,
            stock=5,
            status="Draft",
        )
        db.session.add(draft)
        db.session.commit()
        result["draft"] = draft.id
        return result


@pytest.fixture
def audit(app):
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    return records


def snapshot(app, pid):
    with app.app_context():
        p = db.session.get(Product, pid)
        return {field: getattr(p, field) for field in PRODUCT_FIELDS - {"currency", "image_url"}}


def mutate(client, method, path, payload=DEFINITION):
    kwargs = {"headers": csrf(client)}
    if not path.endswith("/publish"):
        kwargs["json"] = payload
    return client.open(path, method=method, **kwargs)


@pytest.mark.parametrize("account", ["seller", "unverified"])
def test_creation_is_draft_and_uses_server_identity(client, account, audit):
    actor = login(client, account)
    response = mutate(client, "POST", BASE, {**DEFINITION, "name": "  Name  ", "description": " "})
    assert response.status_code == 201, response.json
    product = response.json["product"]
    assert set(product) == PRODUCT_FIELDS
    assert str(uuid.UUID(product["id"])) == product["id"]
    assert product == {
        **DEFINITION,
        "name": "Name",
        "description": "",
        "id": product["id"],
        "seller_id": actor["id"],
        "status": "Draft",
        "currency": "USD",
        "image_url": None,
    }
    events = [r for r in audit if r["event"] == "product_created"]
    assert len(events) == 1 and events[0]["actor_id"] == actor["id"]
    assert events[0]["resource_id"] == product["id"]
    assert "Description" not in json.dumps(audit)


def test_own_listing_filters_before_limit_and_orders_in_sql(app, client, ids):
    own_ids = [str(uuid.UUID(int=i + 1)) for i in range(104)]
    with app.app_context():
        db.session.add_all(
            Product(
                id=pid,
                seller_id=ids["seller"],
                name="List fixture",
                description="",
                price_cents=0,
                stock=0,
                status="Draft" if i % 2 else "Published",
            )
            for i, pid in enumerate(own_ids)
        )
        db.session.add(
            Product(
                id=str(uuid.UUID(int=0)),
                seller_id=ids["unverified"],
                name="Other private draft",
                description="",
                price_cents=0,
                stock=0,
                status="Draft",
            )
        )
        db.session.commit()
    login(client, "seller")
    loaded = []

    def record(session, instance):
        if isinstance(instance, Product):
            loaded.append(instance.seller_id)

    event.listen(Session, "loaded_as_persistent", record)
    try:
        response = client.get(BASE + f"?seller_id={ids['unverified']}&limit=1000&role=Admin")
    finally:
        event.remove(Session, "loaded_as_persistent", record)
    assert response.status_code == 200
    products = response.json["items"]
    assert [p["id"] for p in products] == own_ids[:100]
    assert {p["status"] for p in products} == {"Draft", "Published"}
    assert all(set(p) == PRODUCT_FIELDS and p["seller_id"] == ids["seller"] for p in products)
    assert len(loaded) == 100 and set(loaded) == {ids["seller"]}  # No in-memory owner filtering.
    other = app.test_client()
    login(other, "unverified")
    assert all(p["seller_id"] == ids["unverified"] for p in other.get(BASE).json["items"])


@pytest.mark.parametrize("account", [None, "buyer", "finance", "admin"])
@pytest.mark.parametrize("method,suffix", OPERATIONS)
def test_authentication_and_roles_are_required(client, ids, account, method, suffix):
    if account:
        login(client, account)
    response = mutate(client, method, BASE + suffix.format(id=ids["draft"]))
    assert response.status_code == (403 if account else 401)


@pytest.mark.parametrize("method,suffix", OPERATIONS)
def test_suspended_session_cannot_use_product_api(app, client, ids, method, suffix):
    login(client, "seller")
    headers = csrf(client)
    with app.app_context():
        user = db.session.get(User, ids["seller"])
        user.suspended = True
        user.session_version += 1
        db.session.commit()
    response = client.open(
        BASE + suffix.format(id=ids["draft"]), method=method, json=DEFINITION, headers=headers
    )
    assert response.status_code == 401


@pytest.mark.parametrize("method,suffix", OPERATIONS[1:])
def test_product_mutations_require_csrf(client, ids, method, suffix):
    login(client, "seller")
    response = client.open(BASE + suffix.format(id=ids["draft"]), method=method, json=DEFINITION)
    assert response.status_code == 400 and response.json["error"]["code"] == "csrf_failed"


@pytest.mark.parametrize("method,suffix", OPERATIONS[2:])
@pytest.mark.parametrize("target", ["Private Draft", "Demo Notebook", "missing"])
def test_cross_owner_and_missing_resources_are_denied(app, client, ids, method, suffix, target):
    login(client, "unverified" if target == "Demo Notebook" else "seller")
    pid = str(uuid.uuid4()) if target == "missing" else ids[target]
    before = snapshot(app, pid) if target != "missing" else None
    response = mutate(client, method, BASE + suffix.format(id=pid))
    assert response.status_code == (404 if target == "missing" else 403)
    assert response.json["error"]["code"] == ("not_found" if target == "missing" else "forbidden")
    if before:
        assert snapshot(app, pid) == before


@pytest.mark.parametrize(
    "field", ["id", "seller_id", "status", "seller_verified", "roles", "currency", "extra"]
)
@pytest.mark.parametrize("partial", [False, True])
def test_noncontracted_fields_are_rejected(app, client, ids, field, partial):
    login(client, "seller")
    before = snapshot(app, ids["draft"])
    payload = {**DEFINITION, field: "Published"}
    response = mutate(
        client,
        "PATCH" if partial else "POST",
        BASE + f"/{ids['draft']}" if partial else BASE,
        payload,
    )
    assert response.status_code == 422 and response.json["error"]["code"] == "validation_error"
    assert snapshot(app, ids["draft"]) == before


INVALID_FIELDS = [
    ("name", ""),
    ("name", "  "),
    ("name", "x" * 161),
    ("name", None),
    ("name", 5),
    ("description", None),
    ("description", False),
    ("description", []),
    ("description", "x" * 5001),
    ("name", "nul\x00text"),
    ("description", "\ud800"),
    ("price_cents", True),
    ("price_cents", False),
    ("price_cents", -1),
    ("price_cents", 9_000_000_000_001),
    ("price_cents", 1.5),
    ("price_cents", "125"),
    ("price_cents", None),
    ("stock", True),
    ("stock", False),
    ("stock", -1),
    ("stock", 1_000_001),
    ("stock", 1.5),
    ("stock", "1"),
    ("stock", None),
]


@pytest.mark.parametrize("field,value", INVALID_FIELDS)
@pytest.mark.parametrize("partial", [False, True])
def test_input_types_and_bounds(app, client, ids, field, value, partial):
    login(client, "seller")
    before = snapshot(app, ids["draft"])
    response = mutate(
        client,
        "PATCH" if partial else "POST",
        BASE + f"/{ids['draft']}" if partial else BASE,
        {field: value} if partial else {**DEFINITION, field: value},
    )
    assert response.status_code == 422, response.json
    assert snapshot(app, ids["draft"]) == before


@pytest.mark.parametrize("payload", [None, [], True, 5, "text", {}])
@pytest.mark.parametrize("partial", [False, True])
def test_request_must_be_a_nonempty_json_object(client, ids, payload, partial):
    login(client, "seller")
    response = client.open(
        BASE + f"/{ids['draft']}" if partial else BASE,
        method="PATCH" if partial else "POST",
        data=json.dumps(payload),
        content_type="application/json",
        headers=csrf(client),
    )
    assert response.status_code == 422


@pytest.mark.parametrize("field", sorted(DEFINITION))
def test_creation_requires_all_four_fields(client, field):
    login(client, "seller")
    assert (
        mutate(
            client, "POST", BASE, {k: v for k, v in DEFINITION.items() if k != field}
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    "raw,content_type,status",
    [("{", "application/json", 400), ("", "application/json", 400), ("name=x", "text/plain", 415)],
)
def test_json_transport_errors_use_shared_envelope(client, raw, content_type, status):
    login(client, "seller")
    response = client.post(BASE, data=raw, content_type=content_type, headers=csrf(client))
    assert response.status_code == status and set(response.json) == {"error"}
    assert response.json["error"]["request_id"]


@pytest.mark.parametrize("raw", ["{}", "null", "[]", " ", "status=Published"])
def test_publish_requires_no_body(client, ids, raw):
    login(client, "seller")
    response = client.post(
        BASE + f"/{ids['draft']}/publish",
        data=raw,
        content_type="application/json",
        headers=csrf(client),
    )
    assert response.status_code == 422


def test_draft_patch_publication_and_noop_publish(app, client, ids, audit):
    login(client, "seller")
    pid = ids["draft"]
    before = snapshot(app, pid)
    response = mutate(client, "PATCH", BASE + f"/{pid}", {"description": "", "stock": 0})
    assert response.status_code == 200
    assert snapshot(app, pid) == {**before, "description": "", "stock": 0}
    assert mutate(client, "POST", BASE + f"/{pid}/publish").json["product"]["status"] == "Published"
    assert mutate(client, "POST", BASE + f"/{pid}/publish").status_code == 200
    assert len([r for r in audit if r["event"] == "product_published"]) == 1
    assert len([r for r in audit if r["event"] == "product_updated"]) == 1


def test_maximum_values_and_zero_prices_are_supported(client, ids):
    login(client, "seller")
    response = mutate(
        client,
        "POST",
        BASE,
        {
            "name": "n" * 160,
            "description": "d" * 5000,
            "price_cents": 9_000_000_000_000,
            "stock": 1_000_000,
        },
    )
    assert response.status_code == 201
    response = mutate(client, "PATCH", BASE + f"/{ids['draft']}", {"price_cents": 0, "stock": 0})
    assert response.json["product"]["price_cents"] == response.json["product"]["stock"] == 0


@pytest.mark.parametrize(
    "field,value", [("name", "Renamed"), ("description", ""), ("price_cents", 501), ("stock", 12)]
)
def test_patch_changes_only_the_supplied_field(app, client, ids, field, value):
    login(client, "seller")
    pid = ids["Demo Notebook"]
    before = snapshot(app, pid)
    response = mutate(client, "PATCH", f"{BASE}/{pid}", {field: value})
    assert response.status_code == 200
    assert snapshot(app, pid) == {**before, field: value}


@pytest.mark.parametrize("method,suffix", OPERATIONS[1:])
def test_success_events_follow_the_database_commit(app, client, ids, audit, method, suffix):
    login(client, "seller")
    commits = []
    original = product_routes.emit

    def recorded_commit(session):
        commits.append(True)

    def audited(event_name, **fields):
        assert commits, "a successful product event preceded commit"
        # An independent connection must see the write when its success is logged.
        with Session(db.engine) as reader:
            assert reader.get(Product, fields["resource_id"]) is not None
        original(event_name, **fields)

    event.listen(Session, "after_commit", recorded_commit)
    # Patch only product operation emit; authorization retains its real logger.
    from unittest.mock import patch

    try:
        with patch.object(product_routes, "emit", audited):
            response = mutate(client, method, BASE + suffix.format(id=ids["draft"]))
    finally:
        event.remove(Session, "after_commit", recorded_commit)
    assert response.status_code in {200, 201}
    assert len([r for r in audit if r["event"].startswith("product_")]) == 1


def test_unverified_seller_can_edit_draft_but_not_publish_or_edit_published(app, client, ids):
    login(client, "unverified")
    pid = ids["Private Draft"]
    assert mutate(client, "PATCH", BASE + f"/{pid}", {"name": "Draft edit"}).status_code == 200
    assert mutate(client, "POST", BASE + f"/{pid}/publish").status_code == 403
    with app.app_context():
        db.session.get(Product, pid).status = "Published"
        db.session.commit()
    assert mutate(client, "PATCH", BASE + f"/{pid}", {"stock": 5}).status_code == 403


@pytest.mark.parametrize(
    "change", ["verification", "role", "suspension", "session", "owner", "publication"]
)
def test_current_locked_attributes_override_gate_state(app, client, ids, monkeypatch, change):
    # Model a DB change after the request gate, bypassing ORM synchronization so
    # a handler that reused the gate's cached objects would incorrectly permit.
    account = "unverified" if change == "publication" else "seller"
    login(client, account)
    original = product_routes._lock_actor
    pid = ids["Private Draft"] if change == "publication" else ids["draft"]

    def changed_after_gate(session, actor_id):
        if change in {"owner", "publication"}:
            values = (
                {"seller_id": ids["unverified"]} if change == "owner" else {"status": "Published"}
            )
            session.execute(
                update(Product)
                .where(Product.id == pid)
                .values(**values)
                .execution_options(synchronize_session=False)
            )
        else:
            values = {
                "verification": {"seller_verified": False},
                "role": {"is_seller": False, "seller_verified": False},
                "suspension": {"suspended": True},
                "session": {"session_version": 2},
            }[change]
            session.execute(
                update(User)
                .where(User.id == actor_id)
                .values(**values)
                .execution_options(synchronize_session=False)
            )
        return original(session, actor_id)

    monkeypatch.setattr(product_routes, "_lock_actor", changed_after_gate)
    path = BASE + f"/{pid}" + ("/publish" if change == "verification" else "")
    response = mutate(
        client, "POST" if change == "verification" else "PATCH", path, {"name": "Forbidden"}
    )
    assert response.status_code == 403
    assert snapshot(app, pid)["name"] != "Forbidden"


@pytest.mark.parametrize("failure", ["missing_actor", "stale_session"])
@pytest.mark.parametrize("method,suffix", OPERATIONS[1:])
def test_locked_actor_session_denial_is_audited_without_product_success(
    app, client, ids, audit, monkeypatch, failure, method, suffix
):
    actor = login(client, "seller")
    original = product_routes._lock_actor
    before = snapshot(app, ids["draft"])

    def rejected_actor(session, actor_id):
        if failure == "missing_actor":
            return None  # Simulate the locked lookup no longer finding the gate's actor.
        current = original(session, actor_id)
        current.session_version += 1
        return current

    monkeypatch.setattr(product_routes, "_lock_actor", rejected_actor)
    response = mutate(client, method, BASE + suffix.format(id=ids["draft"]))
    assert response.status_code == 403 and response.json["error"]["code"] == "forbidden"
    assert snapshot(app, ids["draft"]) == before
    action = (
        "product.publish"
        if suffix.endswith("publish")
        else "product.update"
        if suffix
        else "product.create"
    )
    denials = [
        record
        for record in audit
        if record["event"] == "authorization"
        and record["action"] == action
        and record["decision"] == "deny"
    ]
    assert len(denials) == 1
    assert denials[0]["actor_id"] == actor["id"]
    assert denials[0]["policy"] == "account"
    assert denials[0]["reason"] == (
        "actor_missing" if failure == "missing_actor" else "session_revoked"
    )
    assert denials[0]["request_id"] == response.headers["X-Request-ID"]
    assert denials[0]["resource_type"] == "Product"
    assert denials[0]["resource_id"] == (ids["draft"] if suffix else None)
    assert set(denials[0]) == {
        "timestamp",
        "event",
        "request_id",
        "actor_id",
        "action",
        "decision",
        "policy",
        "reason",
        "resource_type",
        "resource_id",
    }
    assert not [record for record in audit if record["event"].startswith("product_")]
    assert "session_version" not in json.dumps(audit)


def test_only_unimplemented_operations_keep_foundation_stub_responses():
    from pathlib import Path

    import yaml

    spec = yaml.safe_load(Path("docs/openapi.yaml").read_text(encoding="utf-8"))
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            if path.startswith(BASE) and method in {"get", "post", "patch"}:
                assert operation["x-status"] == "implemented"
                assert "501" not in operation["responses"]
            elif operation["x-status"] == "stub":
                assert "501" in operation["responses"]


def test_commit_failure_rolls_back_and_emits_no_success_audit(app, client, ids, audit, monkeypatch):
    login(client, "seller")
    before = snapshot(app, ids["draft"])

    def fail_commit(session):
        raise SQLAlchemyError("Internal SQL or confidential database detail")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = mutate(client, "PATCH", BASE + f"/{ids['draft']}", {"name": "Not committed"})
    assert response.status_code == 500 and "confidential" not in response.text
    assert snapshot(app, ids["draft"]) == before
    assert not [r for r in audit if r["event"].startswith("product_")]


def test_published_catalog_and_search_stay_draft_free_and_escape_names(app, client, ids, audit):
    login(client, "seller")
    name = "<script>alert('x')</script> SQL ' OR 1=1 --"
    created = mutate(client, "POST", BASE, {**DEFINITION, "name": name}).json["product"]
    visitor = app.test_client()
    assert visitor.get("/api/products", query_string={"q": name}).json == {"items": []}
    assert visitor.get(f"/api/products/{created['id']}").status_code == 404
    assert mutate(client, "POST", BASE + f"/{created['id']}/publish").status_code == 200
    assert visitor.get("/api/products", query_string={"q": name}).json["items"][0]["name"] == name
    page = visitor.get("/").text
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert all(p["status"] == "Published" for p in visitor.get("/api/products").json["items"])
    assert name not in json.dumps(audit)


def test_product_edits_do_not_rewrite_order_item_snapshots(app, client, ids):
    # Real checkout/inventory/coupons, fake gateway; not end-to-end payment evidence.
    app.extensions["checkout_ports"] = checkout_fakes.ports()
    login(client)
    response = client.post(
        "/api/checkout",
        headers=csrf(client),
        json={
            "items": [{"product_id": ids["Demo Notebook"], "quantity": 1}],
            "shipping_address": "Test address",
            "test_card_label": "TEST-APPROVE",
            "idempotency_key": "product-snapshot-test-key",
        },
    )
    assert response.status_code == 201
    seller = app.test_client()
    login(seller, "seller")
    assert (
        mutate(
            seller,
            "PATCH",
            BASE + f"/{ids['Demo Notebook']}",
            {"name": "New name", "price_cents": 1},
        ).status_code
        == 200
    )
    with app.app_context():
        item = db.session.scalar(
            select(OrderItem).where(OrderItem.order_id == response.json["order"]["id"])
        )
        assert (item.name, item.unit_price_cents) == ("Demo Notebook", 2000)


def test_seller_html_pages_are_available(client):
    login(client, "seller")
    assert client.get("/seller").status_code == 200
    assert client.get("/seller/orders").status_code == 200
