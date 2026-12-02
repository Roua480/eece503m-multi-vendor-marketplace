import re
from html import unescape

from sqlalchemy import select

from marketplace.models import Product, User, db


def test_catalog_links_and_storefront_only_show_the_requested_sellers_published_items(app, client):
    with app.app_context():
        seller = db.session.scalar(select(User).where(User.seed_key == "seller"))
        other = db.session.scalar(select(User).where(User.seed_key == "unverified"))
        other.seller_verified = True
        other.store_name = "Other Demo Shop"
        db.session.add_all(
            [
                Product(
                    name="Seller Draft Only",
                    seller_id=seller.id,
                    description="",
                    price_cents=100,
                    stock=1,
                ),
                Product(
                    name="Other Shop Item",
                    seller_id=other.id,
                    description="",
                    price_cents=100,
                    stock=1,
                    status="Published",
                ),
            ]
        )
        seller_id = seller.id
        other_id = other.id
        db.session.commit()

    home = client.get("/")
    assert f"?seller={seller_id}#collection" in home.text
    assert f"?seller={other_id}#collection" in home.text
    storefront = client.get("/", query_string={"seller": seller_id})
    assert storefront.status_code == 200
    assert "Cedar Store" in storefront.text
    assert "Demo Notebook" in storefront.text
    assert "Seller Draft Only" not in storefront.text
    assert "Other Shop Item" not in storefront.text
    first = client.get("/", query_string={"seller": seller_id, "limit": 1})
    next_link = re.search(r'href="([^"]+after=[^"]+)"', first.text)
    assert next_link
    second = client.get(unescape(next_link[1]).split("#")[0])
    assert second.status_code == 200
    assert ("Demo Notebook" in first.text) != ("Demo Notebook" in second.text)
    assert ("Last Unit" in first.text) != ("Last Unit" in second.text)
    assert "More products from Cedar Store" not in second.text
    assert (
        client.get("/", query_string={"seller": seller_id, "after": "invalid"}).status_code == 422
    )

    with app.app_context():
        db.session.get(User, seller_id).suspended = True
        db.session.commit()
    assert client.get("/", query_string={"seller": seller_id}).status_code == 404
    assert f"?seller={seller_id}#collection" not in client.get("/").text
