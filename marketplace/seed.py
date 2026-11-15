"""Repeatable development seed. Never resets an existing account's password."""

from datetime import UTC, datetime, timedelta

import click
from flask import current_app
from sqlalchemy import select
from werkzeug.security import generate_password_hash

from marketplace.models import Coupon, Product, User, db

DEMO_PASSWORD = "DemoOnly-503M!2026"
ACCOUNTS = [
    ("buyer", "Demo Buyer", {"is_buyer": True}),
    (
        "seller",
        "Verified Seller",
        {"is_buyer": True, "is_seller": True, "seller_verified": True, "store_name": "Cedar Store"},
    ),
    (
        "unverified",
        "Unverified Seller",
        {"is_buyer": True, "is_seller": True, "store_name": "Draft Store"},
    ),
    ("finance", "Finance Officer", {"is_buyer": False, "is_finance": True}),
    (
        "admin",
        "Default Admin",
        {"is_buyer": False, "is_admin": True, "must_reset_credentials": True},
    ),
]


def seed():
    users = {}
    for handle, name, roles in ACCOUNTS:
        email = f"{handle}@demo.local"
        user = db.session.scalar(select(User).where(User.seed_key == handle))
        if user is None:
            user = db.session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                full_name=name,
                email=email,
                phone="+96100000000",
                password_hash=generate_password_hash(DEMO_PASSWORD),
                seed_key=handle,
                **roles,
            )
            db.session.add(user)
            db.session.flush()
        elif user.seed_key is None:
            user.seed_key = handle
        users[handle] = user
    for name, seller, price, stock, status in [
        ("Demo Notebook", "seller", 2000, 10, "Published"),
        ("Last Unit", "seller", 3500, 1, "Published"),
        ("Private Draft", "unverified", 1500, 5, "Draft"),
    ]:
        product = db.session.scalar(
            select(Product).where(Product.name == name, Product.seller_id == users[seller].id)
        )
        if product is None:
            db.session.add(
                Product(
                    name=name,
                    seller_id=users[seller].id,
                    description="Development sample product.",
                    price_cents=price,
                    stock=stock,
                    status=status,
                )
            )
    now = datetime.now(UTC)
    for code, kind, value, start, end, cap in [
        ("WELCOME10", "percentage", 10, -1, 365, 100),
        ("FIXED500", "fixed", 500, -1, 365, 100),
        ("EXPIRED10", "percentage", 10, -10, -1, 10),
        ("LASTUSE", "fixed", 100, -1, 365, 1),
    ]:
        if db.session.scalar(select(Coupon).where(Coupon.code == code)) is None:
            db.session.add(
                Coupon(
                    code=code,
                    type=kind,
                    value=value,
                    valid_from=now + timedelta(days=start),
                    valid_until=now + timedelta(days=end),
                    max_uses=cap,
                    created_by=users["finance"].id,
                )
            )
    db.session.commit()


def register_seed(app):
    @app.cli.command("seed")
    def seed_command():
        """Add missing demo fixtures; only enabled explicitly for development."""
        import os

        if not current_app.testing and os.environ.get("ALLOW_DEMO_SEED") != "true":
            raise click.ClickException("Set ALLOW_DEMO_SEED=true for a development database.")
        seed()
        click.echo("Demo fixtures ready. Existing accounts and counters were preserved.")
