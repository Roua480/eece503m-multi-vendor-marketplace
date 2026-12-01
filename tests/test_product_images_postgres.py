"""Real PostgreSQL lock/quota/replace races for product images."""

import threading

import pytest
from sqlalchemy import func, select

from marketplace.models import Product, ProductImage, User, db
from tests.test_checkout_postgres import _wait_for_user_row_waiter
from tests.test_product_api_postgres import client_for, world
from tests.test_product_images import picture

pytestmark = pytest.mark.postgres
# Explicitly re-export the shared fixture; local request parameters intentionally
# use pytest's fixture name, rather than a copied database setup.
__all__ = ["world"]


@pytest.mark.parametrize("change", ["suspension", "version", "verification", "owner"])
def test_image_write_after_a_real_lock_wait_rechecks_current_rows(world, change):
    app, engine = world["app"], world["engine"]
    product_id = world["products"][0]
    seller_id = world["users"]["seller"][0]
    client, token = client_for(world, "seller")
    results, failures = [], []

    def upload():
        try:
            result = client.put(
                f"/api/seller/products/{product_id}/image",
                data=picture(),
                content_type="image/png",
                headers=token,
            )
            results.append(result.status_code)
        except BaseException as exc:
            failures.append(exc)

    with engine.connect() as writer:
        transaction = writer.begin()
        writer.execute(select(User.id).where(User.id == seller_id).with_for_update())
        values = (
            {"suspended": True}
            if change == "suspension"
            else {"session_version": 2}
            if change == "version"
            else {"seller_verified": False}
        )
        if change != "owner":
            writer.execute(User.__table__.update().where(User.id == seller_id).values(**values))
        else:
            writer.execute(
                Product.__table__.update()
                .where(Product.id == product_id)
                .values(seller_id=world["users"]["other"][0])
            )
        thread = threading.Thread(target=upload)
        thread.start()
        try:
            assert _wait_for_user_row_waiter(engine), "image write did not wait for the actor lock"
        finally:
            transaction.commit()
            thread.join(timeout=30)
    assert not thread.is_alive() and not failures
    assert results == [403]
    with app.app_context():
        assert db.session.get(ProductImage, product_id) is None


def _race(world, requests):
    barrier = threading.Barrier(len(requests))
    results, failures = [], []
    clients = [client_for(world, "seller") for _ in requests]

    def run(client, token, method, product_id):
        try:
            barrier.wait(timeout=10)
            kwargs = {"headers": token}
            if method == "PUT":
                kwargs.update(data=picture(color="blue"), content_type="image/png")
            response = client.open(
                f"/api/seller/products/{product_id}/image", method=method, **kwargs
            )
            results.append(response.status_code)
        except BaseException as exc:
            failures.append(exc)

    threads = [
        threading.Thread(target=run, args=(*client, *request))
        for client, request in zip(clients, requests, strict=True)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert all(not thread.is_alive() for thread in threads) and not failures
    return sorted(results)


def test_parallel_uploads_cannot_exceed_the_per_seller_storage_quota(world, monkeypatch):
    from marketplace import product_images

    monkeypatch.setattr(product_images, "MAX_SELLER_IMAGES", 1)
    products = world["products"][:2]
    assert _race(world, [("PUT", pid) for pid in products]) == [200, 422]
    with world["app"].app_context():
        assert (
            db.session.scalar(
                select(func.count())
                .select_from(ProductImage)
                .where(ProductImage.product_id.in_(products))
            )
            == 1
        )


def test_simultaneous_replace_and_remove_are_atomic_and_preserve_product_metadata(world):
    pid = world["products"][0]
    client, token = client_for(world, "seller")
    assert (
        client.put(
            f"/api/seller/products/{pid}/image",
            data=picture(),
            content_type="image/png",
            headers=token,
        ).status_code
        == 200
    )
    with world["app"].app_context():
        before = db.session.get(ProductImage, pid).data
    assert _race(world, [("PUT", pid), ("DELETE", pid)]) == [200, 200]
    with world["app"].app_context():
        image = db.session.get(ProductImage, pid)
        assert image is None or image.data != before
        product = db.session.get(Product, pid)
        assert (
            product.name == "Original name" and product.price_cents == 1000 and product.stock == 5
        )
