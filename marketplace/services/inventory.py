"""Checkout stock operations in the caller's transaction (owned by checkout)."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from marketplace.models import Product
from marketplace.services.errors import ConflictError, ValidationError


def _quantities(items):
    # Checkout supplies validated, unique items. Defend the write boundary too:
    # duplicate lines must never silently overwrite a requested quantity.
    wanted = {}
    for item in items:
        product_id, quantity = item["product_id"], item["quantity"]
        if product_id in wanted or type(quantity) is not int or not 1 <= quantity <= 1_000_000:
            raise ValidationError("Items require unique products and positive integer quantities.")
        wanted[product_id] = quantity
    if not wanted:
        raise ValidationError("At least one product is required.")
    return wanted


def load_checkout_products(session: Session, items, *, lock) -> list[Product]:
    """Return current ORM rows; locks, when requested, live until the caller ends its transaction."""
    wanted = _quantities(items)
    query = (
        select(Product)
        .where(Product.id.in_(wanted))
        .order_by(Product.id)
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    products = list(session.scalars(query))
    if len(products) != len(wanted) or any(p.status != "Published" for p in products):
        raise ValidationError("One or more products are unavailable.")
    if any(p.stock < wanted[p.id] for p in products):
        raise ConflictError("Insufficient stock for one or more products.")
    return products


def decrement_stock(session: Session, products, items) -> None:
    """Subtract once per locked row. Any failure requires the caller to roll back the whole checkout."""
    wanted = _quantities(items)
    ordered = sorted(products, key=lambda product: product.id)
    if len(ordered) != len(wanted) or {p.id for p in ordered} != set(wanted):
        raise ValidationError("Products do not match the requested items.")
    for product in ordered:
        result = session.execute(
            update(Product)
            .where(Product.id == product.id, Product.stock >= wanted[product.id])
            .values(stock=Product.stock - wanted[product.id])
            .execution_options(synchronize_session="fetch")
        )
        if result.rowcount != 1:
            raise ConflictError("Insufficient stock for one or more products.")
