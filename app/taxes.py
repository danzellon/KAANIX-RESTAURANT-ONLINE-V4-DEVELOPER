"""Single company-configured GST calculation shared by POS and Restaurant orders."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MONEY = Decimal("0.01")


def tax_configuration(pos):
    values = pos or {}
    try:
        rate = Decimal(str(values.get("tax_rate") or 0)).quantize(Decimal("0.0001"))
    except (InvalidOperation, TypeError, ValueError):
        rate = Decimal("0")
    order_types = {x.strip().upper() for x in str(values.get("tax_order_types") or "").split(",") if x.strip()}
    branches = {int(x.strip()) for x in str(values.get("tax_branch_ids") or "").split(",") if x.strip().isdigit()}
    return {"enabled": bool(values.get("tax_enabled")) and Decimal("0") <= rate <= Decimal("100"),
            "name": str(values.get("tax_name") or "GST")[:40], "rate": rate,
            "inclusive": bool(values.get("tax_inclusive")), "order_types": order_types,
            "branch_ids": branches, "effective_from": str(values.get("tax_effective_from") or ""),
            "effective_to": str(values.get("tax_effective_to") or "")}


def calculate_tax(pos, taxable_amount, order_type, branch_id, on_date=None):
    config = tax_configuration(pos); taxable = Decimal(str(taxable_amount)).quantize(MONEY)
    today = on_date or date.today()
    if not config["enabled"] or (config["order_types"] and str(order_type).upper() not in config["order_types"]) or (config["branch_ids"] and int(branch_id) not in config["branch_ids"]):
        return Decimal("0.00"), taxable, config
    try:
        if config["effective_from"] and today < date.fromisoformat(config["effective_from"]):return Decimal("0.00"),taxable,config
        if config["effective_to"] and today > date.fromisoformat(config["effective_to"]):return Decimal("0.00"),taxable,config
    except ValueError:
        return Decimal("0.00"), taxable, config
    rate=config["rate"]/Decimal("100")
    if config["inclusive"]:
        tax=(taxable-(taxable/(Decimal("1")+rate))).quantize(MONEY,rounding=ROUND_HALF_UP) if rate else Decimal("0.00")
        return tax,taxable,config
    tax=(taxable*rate).quantize(MONEY,rounding=ROUND_HALF_UP)
    return tax,(taxable+tax).quantize(MONEY),config
