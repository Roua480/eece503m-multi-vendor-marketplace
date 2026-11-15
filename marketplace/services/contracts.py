"""Shared result types, ready for feature implementations. No business logic here."""

from dataclasses import dataclass
from typing import TypedDict

from marketplace.models import Order


@dataclass(frozen=True)
class CouponQuote:
    coupon_id: str | None
    discount_cents: int


class VerifiedPayment(TypedDict):
    protocol_version: int
    charge_id: str
    status: str
    amount_cents: int
    currency: str
    idempotency_key: str
    request_hash: str


@dataclass(frozen=True)
class CheckoutResult:
    order: Order
    replayed: bool
