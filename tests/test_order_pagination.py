"""Shared pagination on the Buyer and Seller order lists (format: marketplace/pagination.py).

Every owned order is reachable page by page, each page is still capped at 100, and the
owner filter applies on every page, including when ``after`` is someone else's order ID.
"""

import pytest
from sqlalchemy import select

from marketplace.models import Order, db
from tests.conftest import login
from tests.test_seller_orders import make_order, orders  # noqa: F401 (fixture)

LISTS = {
    "buyer": ("/api/buyer/orders", "/orders", Order.buyer_id),
    "seller": ("/api/seller/orders", "/seller/orders", Order.seller_id),
}


def seed(app, orders, mine=120, foreign=30):  # noqa: F811
    users = orders["users"]
    with app.app_context():
        for _ in range(mine):  # The Buyer buys from the Seller: owned by both accounts.
            make_order(db.session, users["buyer"], users["seller"], orders["product"])
        for _ in range(foreign):  # Another Buyer at this Seller; this Buyer at another Seller.
            make_order(db.session, users["unverified"], users["seller"], orders["product"])
            make_order(db.session, users["buyer"], users["unverified"], orders["product"])
        db.session.commit()


def owned(app, account, users):
    column = LISTS[account][2]
    with app.app_context():
        return sorted(db.session.scalars(select(Order.id).where(column == users[account])))


def walk(client, base, limit=None):
    pages, after = [], None
    while True:
        query = {key: value for key, value in (("limit", limit), ("after", after)) if value}
        response = client.get(base, query_string=query)
        assert response.status_code == 200
        pages.append([order["id"] for order in response.json["items"]])
        after = response.json["next_after"]
        if after is None:
            return pages
        assert after == pages[-1][-1] and len(pages) < 50


@pytest.mark.parametrize("account", ["buyer", "seller"])
def test_every_owned_order_is_reachable_and_no_foreign_one_appears(app, client, orders, account):  # noqa: F811
    seed(app, orders)
    login(client, account)
    expected = owned(app, account, orders["users"])
    assert len(expected) > 100
    pages = walk(client, LISTS[account][0])
    assert all(len(page) <= 100 for page in pages) and len(pages[0]) == 100
    assert [order for page in pages for order in page] == expected  # All, once, in order.
    assert [len(page) for page in walk(client, LISTS[account][0], limit=40)][-1] <= 40


@pytest.mark.parametrize("account", ["buyer", "seller"])
def test_a_foreign_order_id_as_cursor_reveals_nothing(app, client, orders, account):  # noqa: F811
    seed(app, orders, mine=5, foreign=5)
    users = orders["users"]
    column = LISTS[account][2]
    with app.app_context():
        foreign = db.session.scalars(select(Order.id).where(column != users[account])).first()
    login(client, account)
    response = client.get(LISTS[account][0], query_string={"after": foreign})
    assert response.status_code == 200
    ids = [order["id"] for order in response.json["items"]]
    assert foreign not in ids
    assert ids == [order for order in owned(app, account, users) if order > foreign]


@pytest.mark.parametrize("account", ["buyer", "seller"])
@pytest.mark.parametrize("query", [{"limit": "0"}, {"limit": "101"}, {"after": "not-an-id"}])
def test_bad_page_parameters_are_rejected(client, orders, account, query):  # noqa: F811
    login(client, account)
    response = client.get(LISTS[account][0], query_string=query)
    assert response.status_code == 422
    assert response.json["error"]["code"] == "validation_error"
    page = client.get(LISTS[account][1], query_string=query)
    assert page.status_code == 422 and b"This page link is not valid." in page.data


@pytest.mark.parametrize("account", ["buyer", "seller"])
def test_pages_link_to_the_next_orders_and_back(app, client, orders, account):  # noqa: F811
    seed(app, orders)
    login(client, account)
    expected = owned(app, account, orders["users"])
    first = client.get(LISTS[account][1])
    assert first.status_code == 200
    assert f'after={expected[99]}" rel="next"'.encode() in first.data
    second = client.get(LISTS[account][1], query_string={"after": expected[99]})
    assert second.status_code == 200
    assert b'rel="next"' not in second.data and b"First orders" in second.data
    assert all(order.encode() in second.data for order in expected[100:])
    assert expected[0].encode() not in second.data


@pytest.mark.parametrize(
    "who,path,status",
    [
        ("finance", "/api/buyer/orders", 403),
        ("finance", "/orders", 403),
        ("buyer", "/api/seller/orders", 403),
        ("buyer", "/seller/orders", 403),
        (None, "/api/buyer/orders", 401),
        (None, "/api/seller/orders", 401),
        (None, "/api/finance/payments", 401),
    ],
)
@pytest.mark.parametrize(
    "query", [{"limit": "abc"}, {"after": "00000000-0000-4000-8000-000000000000"}]
)
def test_page_parameters_never_bypass_the_role(client, who, path, status, query):
    if who:
        login(client, who)
    assert client.get(path, query_string=query).status_code == status  # Never 422.
