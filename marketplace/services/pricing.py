"""Server-side money arithmetic for checkout (Abd Rahman).

All amounts are integer USD cents. No float ever enters a calculation. Percentage
discounts use Decimal with ROUND_HALF_UP to the cent, and every discount is capped at
the order subtotal so a total can never become negative. Coupon owners (Mhamad) may
reuse these helpers so preview and checkout always agree to the cent.
"""

from decimal import ROUND_HALF_UP, Decimal

from marketplace.services.errors import ValidationError

MAX_CENTS = 9_000_000_000_000  # Contract range for every stored or charged amount.


def _cents(value, name):
    # bool is a subclass of int; True must never be accepted as one cent.
    if type(value) is not int or not 0 <= value <= MAX_CENTS:
        raise ValidationError(f"{name} must be integer cents within the allowed range.")
    return value


def line_total_cents(unit_price_cents, quantity):
    _cents(unit_price_cents, "Unit price")
    if type(quantity) is not int or quantity < 1:
        raise ValidationError("Quantity must be a positive integer.")
    return _cents(unit_price_cents * quantity, "Line total")


def subtotal_cents(lines):
    """Sum (unit_price_cents, quantity) pairs taken from the database, never the client."""
    total = 0
    for unit_price, quantity in lines:
        total += line_total_cents(unit_price, quantity)
        if total > MAX_CENTS:
            raise ValidationError("Order total exceeds the allowed amount.")
    return total


def percentage_discount_cents(subtotal, percent):
    """Whole-percent discount, rounded half up to the cent and capped at the subtotal."""
    _cents(subtotal, "Subtotal")
    if type(percent) is not int or not 1 <= percent <= 100:
        raise ValidationError("Percentage must be a whole number from 1 to 100.")
    exact = Decimal(subtotal) * Decimal(percent) / Decimal(100)
    rounded = int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return min(rounded, subtotal)


def fixed_discount_cents(subtotal, value_cents):
    _cents(subtotal, "Subtotal")
    if type(value_cents) is not int or not 1 <= value_cents <= MAX_CENTS:
        raise ValidationError("Fixed discount must be positive integer cents.")
    return min(value_cents, subtotal)


def apply_discount(subtotal, discount):
    """Return (discount, total). The discount can never exceed the subtotal."""
    _cents(subtotal, "Subtotal")
    _cents(discount, "Discount")
    applied = min(discount, subtotal)
    return applied, subtotal - applied
