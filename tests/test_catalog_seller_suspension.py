"""T42 visibility uses current seller state without rewriting publication."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace.models import Order, Product, User, db
from marketplace.routes import product_context
from tests import checkout_fakes
from tests.checkout_fakes import FakeGateway
from tests.conftest import csrf, login
from tests.test_checkout import body, count, post, stock


@pytest.fixture
def listing(app):
    with app.app_context():
        product = db.session.scalar(select(Product).where(Product.name == "Demo Notebook"))
        return product.id, product.seller_id, product.name


def suspend(app, seller_id, value):
    with app.app_context():
        db.session.get(User, seller_id).suspended = value
        db.session.commit()


@pytest.mark.parametrize("account", [None, "buyer", "unverified", "finance", "admin"])
def test_suspension_hides_catalog_and_search_then_reactivation_restores(
    app, client, listing, account
):
    product_id, seller_id, name = listing
    if account:
        if account == "admin":
            with app.app_context():
                admin = db.session.scalar(select(User).where(User.is_admin.is_(True)))
                admin.must_reset_credentials = False
                db.session.commit()
        login(client, account)
    assert product_id in [p["id"] for p in client.get("/api/products").json["items"]]
    suspend(app, seller_id, True)
    for suffix in ("", "?q=Notebook"):
        assert product_id not in [
            p["id"] for p in client.get("/api/products" + suffix).json["items"]
        ]
        page = client.get("/" + suffix)
        assert page.status_code == 200
        assert name.encode() not in page.data
    assert client.get(f"/api/products/{product_id}").status_code == (
        200 if account == "admin" else 404
    )
    suspend(app, seller_id, False)
    assert product_id in [p["id"] for p in client.get("/api/products").json["items"]]
    with app.app_context():
        assert db.session.get(Product, product_id).status == "Published"


def test_checkout_selection_hides_suspended_seller_and_drafts_stay_hidden(app, client, listing):
    product_id, seller_id, name = listing
    login(client)
    assert name.encode() in client.get("/checkout").data
    suspend(app, seller_id, True)
    assert name.encode() not in client.get("/checkout").data
    with app.app_context():
        db.session.get(Product, product_id).status = "Draft"
        db.session.commit()
    suspend(app, seller_id, False)
    assert client.get(f"/api/products/{product_id}").status_code == 404
    assert product_id not in [p["id"] for p in client.get("/api/products").json["items"]]
    assert name.encode() not in client.get("/checkout").data


def test_seller_own_draft_and_published_access_preserved(app, client, listing):
    product_id, seller_id, _ = listing
    login(client, "seller")
    for status in ("Published", "Draft"):
        with app.app_context():
            db.session.get(Product, product_id).status = status
            db.session.commit()
        assert client.get(f"/api/products/{product_id}").status_code == 200
        assert product_id in [p["id"] for p in client.get("/api/seller/products").json["items"]]
    suspend(app, seller_id, True)
    assert client.get("/api/seller/products").status_code == 401


def test_admin_suspend_reactivate_changes_visibility_without_publication_mutation(app, listing):
    product_id, seller_id, _ = listing
    gateway = FakeGateway()
    app.extensions["checkout_ports"] = checkout_fakes.ports(gateway)
    with app.app_context():
        admin = db.session.scalar(select(User).where(User.is_admin.is_(True)))
        admin.must_reset_credentials = False
        db.session.commit()
    staff, buyer = app.test_client(), app.test_client()
    login(staff, "admin")
    login(buyer)
    for operation, expected in (("suspend", 404), ("reactivate", 200)):
        response = staff.post(
            f"/api/admin/accounts/{seller_id}/{operation}", json={}, headers=csrf(staff)
        )
        assert response.status_code == 200
        assert buyer.get(f"/api/products/{product_id}").status_code == expected
        visible = product_id in [p["id"] for p in buyer.get("/api/products").json["items"]]
        assert visible is (operation == "reactivate")
        with app.app_context():
            assert db.session.get(Product, product_id).status == "Published"
        purchase = post(buyer, body(product_id))
        if operation == "suspend":
            assert purchase.status_code == 403
            assert purchase.json["error"]["details"]["checkout_retired"] is True
            assert gateway.calls == 0 and count(app, Order) == 0
            assert stock(app, product_id) == 10
        else:
            assert purchase.status_code == 201
            assert gateway.calls == 1 and count(app, Order) == 1
            assert stock(app, product_id) == 9


def test_direct_visibility_reads_database_even_with_stale_seller_in_identity_map(app, listing):
    product_id, seller_id, _ = listing
    with app.test_request_context():
        cached = db.session.get(User, seller_id)
        assert cached.suspended is False
        with Session(db.engine) as writer:
            writer.get(User, seller_id).suspended = True
            writer.commit()
        assert cached.suspended is False  # Deliberately stale ORM object.
        assert product_context(product_id)["resource"] is None


def test_suspended_listings_are_filtered_before_the_cap(app, client, listing):
    _, seller_id, _ = listing
    with app.app_context():
        active_seller = db.session.scalar(select(User).where(User.email == "unverified@demo.local"))
        active_seller.seller_verified = True
        db.session.get(User, seller_id).suspended = True
        db.session.add_all(
            Product(
                id=f"00000000-0000-4000-8000-{index:012d}",
                seller_id=seller_id,
                name="Cap visibility hidden",
                description="",
                price_cents=100,
                stock=1,
                status="Published",
            )
            for index in range(101)
        )
        active = Product(
            id="ffffffff-ffff-4fff-8fff-ffffffffffff",
            seller_id=active_seller.id,
            name="Cap visibility eligible",
            description="",
            price_cents=100,
            stock=1,
            status="Published",
        )
        db.session.add(active)
        db.session.commit()
        active_id = active.id

    for suffix in ("", "?q=Cap visibility"):
        response = client.get("/api/products" + suffix)
        assert response.status_code == 200
        assert active_id in [product["id"] for product in response.json["items"]]
        assert b"Cap visibility eligible" in client.get("/" + suffix).data
        assert b"Cap visibility hidden" not in client.get("/" + suffix).data
    login(client)
    selection = client.get("/checkout")
    assert selection.status_code == 200
    assert b"Cap visibility eligible" in selection.data
    assert b"Cap visibility hidden" not in selection.data
