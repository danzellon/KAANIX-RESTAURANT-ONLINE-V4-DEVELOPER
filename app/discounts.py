"""Shared discount parsing and currency-safe calculation rules."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MONEY = Decimal("0.01")


def configured_discount_presets(pos_settings):
    raw = (pos_settings or {}).get("discount_presets", "5,10,15")
    values = raw if isinstance(raw, (list, tuple)) else str(raw).split(",")
    presets = []
    for value in values:
        try:
            number = Decimal(str(value).strip())
        except (InvalidOperation, TypeError, ValueError):
            continue
        if number.is_finite() and 0 < number <= 100 and number not in presets:
            presets.append(number)
    return [format(value.normalize(), "f") for value in presets[:8]]


def calculate_discount(subtotal, discount_type="NONE", discount_value=0):
    """Return (type, entered value, currency amount, payable), or raise ValueError."""
    subtotal = Decimal(str(subtotal)).quantize(MONEY, rounding=ROUND_HALF_UP)
    kind = str(discount_type or "NONE").strip().upper()
    try:
        value = Decimal(str(discount_value if discount_value not in (None, "") else 0))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Invalid discount")
    if not value.is_finite() or value < 0 or kind not in {"NONE", "FIXED", "PERCENT"}:
        raise ValueError("Invalid discount")
    if kind == "PERCENT":
        if value > 100:
            raise ValueError("Percentage discount cannot exceed 100")
        amount = (subtotal * value / Decimal("100")).quantize(MONEY, rounding=ROUND_HALF_UP)
    elif kind == "FIXED":
        amount = value.quantize(MONEY, rounding=ROUND_HALF_UP)
        if amount > subtotal:
            raise ValueError("Discount cannot exceed subtotal")
    else:
        kind, value, amount = "NONE", Decimal("0"), Decimal("0")
    return kind, value, amount, subtotal - amount
