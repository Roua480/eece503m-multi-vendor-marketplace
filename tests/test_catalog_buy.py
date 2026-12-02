import re

from sqlalchemy import select

from marketplace.models import Product, db
from marketplace.seed import DEMO_PASSWORD
from tests.conftest import csrf, login


def test_catalog_and_storefront_buy_preserves_selection_through_sign_in(app, client):
    with app.app_context():
        product = db.session.scalar(select(Product).where(Product.name == "Demo Notebook"))
        product_id, seller_id = product.id, product.seller_id

    login_url = f"/login?product={product_id}"
    assert login_url in client.get("/").text
    assert login_url in client.get("/", query_string={"seller": seller_id}).text
    form = {"email": "buyer@demo.local", "password": DEMO_PASSWORD}
    token = csrf(client)["X-CSRFToken"]
    failure = client.post(login_url, data=form | {"csrf_token": token, "password": "wrong"})
    assert failure.status_code == 401
    response = client.post(login_url, data=form | {"csrf_token": token})
    assert response.location == f"/checkout?product={product_id}"
    page = client.get(response.location)
    assert re.search(rf'id="qty-{product_id}"[^>]+value="1"', page.text)
    assert len(re.findall(r'data-product="[^"]+"[^>]+value="1"', page.text)) == 1
    assert response.location in client.get("/").text

    with app.app_context():
        db.session.get(Product, product_id).stock = 0
        db.session.commit()
    page = client.get(response.location)
    assert "no longer available" in page.text
    assert f'id="qty-{product_id}"' not in page.text


def test_buy_does_not_select_own_products(app, client):
    with app.app_context():
        product = db.session.scalar(select(Product).where(Product.name == "Demo Notebook"))
        product_id = product.id
    login(client, "seller")
    assert f"product={product_id}" not in client.get("/").text
    assert (
        "no longer available" in client.get("/checkout", query_string={"product": product_id}).text
    )
