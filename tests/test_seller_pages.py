"""Seller W5: rendered escaping, owner scoping and real JSON API form targets."""

from html.parser import HTMLParser
from pathlib import Path
from uuid import UUID

import pytest
import yaml
from sqlalchemy import event, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from marketplace.models import Order, OrderItem, Product, User, db
from tests.conftest import csrf, login
from tests.test_seller_orders import make_order


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.text = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)

    @property
    def forms(self):
        return [attrs for tag, attrs in self.tags if tag == "form"]


@pytest.mark.parametrize("path", ["/seller", "/seller/orders"])
@pytest.mark.parametrize(
    "account,code", [(None, 401), ("buyer", 403), ("finance", 403), ("admin", 403)]
)
def test_seller_pages_require_seller_role(client, path, account, code):
    if account:
        login(client, account)
    assert client.get(path).status_code == code


def test_seller_product_page_escapes_stored_text_in_display_and_form_attributes(app, client):
    attack = '"><script>alert(1)</script><img src=x onerror=alert(2)>'
    description = "</textarea><script>alert(3)</script>&\"'"
    with app.app_context():
        seller = db.session.scalar(select(User).where(User.seed_key == "seller"))
        product = Product(
            seller_id=seller.id,
            name=attack,
            description=description,
            price_cents=9000000000000,
            stock=0,
            status="Draft",
        )
        db.session.add(product)
        db.session.commit()
        product_id = product.id
    login(client, "seller")
    response = client.get("/seller")
    assert response.status_code == 200
    page = Page(response.text)
    assert attack in page.text and description in page.text
    assert any(tag == "input" and attrs.get("value") == attack for tag, attrs in page.tags)
    assert not any(tag == "img" or "onerror" in attrs for tag, attrs in page.tags)
    # The shared shell adds only the existing, same-origin theme bootstrap asset.
    # Exact script enumeration continues to reject injected/inline scripts.
    assert [attrs["src"] for tag, attrs in page.tags if tag == "script"] == [
        "/assets/accounts.js",
        "/assets/seller.js",
    ]
    assert b"<script>alert" not in response.data
    assert b"$90000000000.00" in response.data
    assert b'value="90000000000.00"' in response.data
    assert b"Private Draft" not in response.data
    assert {form["action"] for form in page.forms} >= {
        "/api/seller/products",
        f"/api/seller/products/{product_id}",
        f"/api/seller/products/{product_id}/publish",
    }
    assert all(form["method"] == "post" for form in page.forms)
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert "unsafe-inline" not in response.headers["Content-Security-Policy"]


def test_unverified_drafts_and_action_hints_use_central_configuration(app, client):
    login(client, "unverified")
    response = client.get("/seller")
    assert b"Unverified seller" in response.data and b"Private Draft" in response.data
    forms = Page(response.text).forms
    assert {form["data-seller-form"] for form in forms} == {"create", "edit", "image"}
    assert all("publish" not in form["action"] for form in forms)
    app.extensions["policy_engine"].actions["product.update"]["roles"] = []
    app.extensions["policy_engine"].actions["product.create"]["roles"] = []
    app.extensions["policy_engine"].actions["product.image_update"]["roles"] = []
    assert Page(client.get("/seller").text).forms == []


def test_seller_orders_escape_historical_items_addresses_and_tracking(app, client):
    attack = '<script>alert("stored")</script><img src=x onerror=alert(1)>'
    with app.app_context():
        users = {u.seed_key: u.id for u in db.session.scalars(select(User))}
        product = db.session.scalar(select(Product).where(Product.name == "Demo Notebook"))
        states = {}
        for state in ("Paid", "Failed", "Shipped", "Delivered"):
            order = make_order(
                db.session, users["buyer"], users["seller"], product.id, status=state
            )
            order.shipping_address = attack
            if state in {"Shipped", "Delivered"}:
                order.tracking_number = attack
            db.session.flush()
            db.session.scalar(select(OrderItem).where(OrderItem.order_id == order.id)).name = attack
            states[state] = order.id
        foreign = make_order(db.session, users["buyer"], users["unverified"], product.id)
        foreign_id = foreign.id
        db.session.commit()
    login(client, "seller")
    response = client.get("/seller/orders", query_string={"seller_id": users["unverified"]})
    assert response.status_code == 200
    page = Page(response.text)
    assert attack in page.text and b"<script>alert" not in response.data
    assert not any(tag == "img" or "onerror" in attrs for tag, attrs in page.tags)
    assert foreign_id not in response.text
    for state, order_id in states.items():
        assert state in page.text and order_id in page.text
    assert [form["action"] for form in page.forms] == [f"/api/seller/orders/{states['Paid']}/ship"]
    # Opening either page is a read: no state transition and no product write.
    with app.app_context():
        assert {
            o.status
            for o in db.session.scalars(select(Order).where(Order.seller_id == users["seller"]))
        } == set(states)
    app.extensions["policy_engine"].actions["order.ship"]["roles"] = []
    assert Page(client.get("/seller/orders").text).forms == []


@pytest.mark.parametrize("path,model", [("/seller", Product), ("/seller/orders", Order)])
def test_seller_pages_filter_owners_before_limit_and_materialization(app, client, path, model):
    own_ids = [str(UUID(int=i)) for i in range(1, 105)]
    with app.app_context():
        users = {u.seed_key: u.id for u in db.session.scalars(select(User))}
        product_id = db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))
        for row_id, owner in [(str(UUID(int=0)), users["unverified"])] + [
            (i, users["seller"]) for i in reversed(own_ids)
        ]:
            if model is Product:
                db.session.add(
                    Product(
                        id=row_id,
                        seller_id=owner,
                        name="Scoped fixture",
                        description="",
                        price_cents=0,
                        stock=0,
                        status="Draft",
                    )
                )
            else:
                make_order(db.session, users["buyer"], owner, product_id, order_id=row_id)
        db.session.commit()
    login(client, "seller")
    loaded = []

    def observe(session, instance):
        if isinstance(instance, model):
            loaded.append((instance.id, instance.seller_id))

    event.listen(Session, "loaded_as_persistent", observe)
    try:
        if model is Order:  # Paginated list: a client-sent limit above 100 is refused.
            refused = client.get(path, query_string={"limit": 1000})
            assert refused.status_code == 422 and loaded == []
            response = client.get(path, query_string={"seller_id": users["unverified"]})
        else:
            limited = {"seller_id": users["unverified"], "limit": 1000}
            response = client.get(path, query_string=limited)
    finally:
        event.remove(Session, "loaded_as_persistent", observe)
    assert response.status_code == 200
    assert loaded == [(i, users["seller"]) for i in own_ids[:100]]


@pytest.mark.parametrize("path", ["/seller", "/seller/orders"])
@pytest.mark.parametrize("change", ["suspension", "revocation", "role"])
def test_seller_pages_recheck_existing_sessions(app, client, path, change):
    user_id = login(client, "seller")["id"]
    with app.app_context():
        user = db.session.get(User, user_id)
        if change == "suspension":
            user.suspended = True
        elif change == "revocation":
            user.session_version += 1
        else:
            user.is_seller = False
            user.seller_verified = False
        db.session.commit()
    assert client.get(path).status_code == (403 if change == "role" else 401)


@pytest.mark.parametrize("path", ["/seller", "/seller/orders"])
def test_page_load_failure_has_safe_reload_and_no_mutation_controls(app, client, monkeypatch, path):
    login(client, "seller")

    def fail(*args, **kwargs):
        raise SQLAlchemyError("PRIVATE DATABASE DETAIL")

    monkeypatch.setattr(db.session, "scalars", fail)
    response = client.get(path)
    assert response.status_code == 500
    spec = yaml.safe_load(Path("docs/openapi.yaml").read_text(encoding="utf-8"))
    assert response.mimetype in spec["paths"][path]["get"]["responses"]["500"]["content"]
    assert b"Try again" in response.data and b"PRIVATE DATABASE DETAIL" not in response.data
    assert Page(response.text).forms == []


def test_empty_states_navigation_asset_and_csrf_stay_available(app, client):
    login(client, "unverified")
    with app.app_context():
        db.session.query(Product).filter(Product.status == "Draft").delete()
        db.session.commit()
    assert b"You have no products yet" in client.get("/seller").data
    assert b"You have no orders yet" in client.get("/seller/orders").data
    assert b"My products</a>" in client.get("/").data
    asset = client.get("/assets/seller.js")
    assert asset.status_code == 200 and asset.mimetype == "text/javascript"
    assert client.post("/api/seller/products", json={}).status_code == 400
    assert client.post("/api/seller/products", json={}, headers=csrf(client)).status_code == 422


def test_rendered_form_targets_and_tokens_drive_real_product_and_shipping_handlers(app, client):
    actor = login(client, "seller")

    def controls(path):
        page = Page(client.get(path).text)
        token = next(
            attrs["content"]
            for tag, attrs in page.tags
            if tag == "meta" and attrs.get("name") == "csrf-token"
        )
        return page.forms, {"X-CSRFToken": token}

    forms, headers = controls("/seller")
    create = next(form for form in forms if form["data-seller-form"] == "create")
    definition = {
        "name": "<script>draft</script>",
        "description": "<b>Text</b>",
        "price_cents": 115,
        "stock": 3,
    }
    response = client.post(create["action"], json=definition, headers=headers)
    assert response.status_code == 201
    product_id = response.json["product"]["id"]
    assert response.json["product"]["status"] == "Draft"
    forms, headers = controls("/seller")
    edit = next(form for form in forms if form["action"] == f"/api/seller/products/{product_id}")
    # A sale committed after page load must survive an unrelated partial edit.
    with app.app_context():
        db.session.get(Product, product_id).stock = 1
        db.session.commit()
    response = client.open(
        edit["action"], method=edit["data-method"], json={"name": "Renamed"}, headers=headers
    )
    assert response.status_code == 200 and response.json["product"]["stock"] == 1
    response = client.open(
        edit["action"], method=edit["data-method"], json={"stock": 4}, headers=headers
    )
    assert response.status_code == 200 and response.json["product"]["stock"] == 4
    publish = next(
        form for form in forms if form["action"] == f"/api/seller/products/{product_id}/publish"
    )
    response = client.post(publish["action"], headers=headers)
    assert response.status_code == 200 and response.json["product"]["status"] == "Published"
    with app.app_context():
        buyer_id = db.session.scalar(select(User.id).where(User.seed_key == "buyer"))
        order = make_order(db.session, buyer_id, actor["id"], product_id)
        db.session.commit()
        order_id = order.id
    forms, headers = controls("/seller/orders")
    ship = next(form for form in forms if form["action"] == f"/api/seller/orders/{order_id}/ship")
    response = client.post(
        ship["action"], json={"tracking_number": "<script>tracking</script>"}, headers=headers
    )
    assert response.status_code == 200 and response.json["order"]["status"] == "Shipped"
    page = client.get("/seller/orders")
    assert b"&lt;script&gt;tracking&lt;/script&gt;" in page.data
    assert not any(form["action"] == ship["action"] for form in Page(page.text).forms)
    assert (
        client.post(
            ship["action"], json={"tracking_number": "overwrite"}, headers=headers
        ).status_code
        == 403
    )
