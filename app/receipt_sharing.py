"""Free, user-reviewed WhatsApp handoff helpers for committed transactions."""

import re
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

FOOTER = "Powered by KAANIX"


def normalize_pakistan_mobile(value):
    text=str(value or "").strip()
    if not text:return ""
    compact=re.sub(r"[\s()\-.]", "", text)
    if compact.startswith("00"):compact="+"+compact[2:]
    if compact.startswith("+"):compact=compact[1:]
    if compact.startswith("03") and len(compact)==11:compact="92"+compact[1:]
    elif compact.startswith("3") and len(compact)==10:compact="92"+compact
    if not re.fullmatch(r"923\d{9}",compact):return ""
    return compact


def whatsapp_handoff_url(phone, message):
    """Return a user-initiated text handoff URL, or blank for an unusable phone."""
    normalized=normalize_pakistan_mobile(phone)
    return f"https://wa.me/{normalized}?text={quote(str(message or ''), safe='')}" if normalized and message else ""


def natural_quantity(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return str(value or "0")
    text = format(number, "f").rstrip("0").rstrip(".")
    return text or "0"


def grouped_amount(value):
    try:
        number = Decimal(str(value).replace(",", ""))
    except (InvalidOperation, TypeError, ValueError):
        return str(value or "0")
    sign="-" if number<0 else "";integer,fraction=f"{abs(number):.2f}".split(".")
    if len(integer)>3:
        lead,tail=integer[:-3],integer[-3:];groups=[]
        while lead:groups.insert(0,lead[-2:]);lead=lead[:-2]
        integer=",".join(groups+[tail])
    return f"{sign}{integer}.{fraction}"


def _finish(parts):
    cleaned = [str(part).strip() for part in parts if str(part or "").strip()]
    cleaned = [part for part in cleaned if part != FOOTER and
               "Prepared for WhatsApp" not in part]
    return "\n".join(cleaned + [FOOTER])


def receipt_whatsapp_message(restaurant, number, occurred_at, amount, currency, lines,
                             public_url=None, payment_allocations=None, subtotal=None,
                             discount=None, tax=None, customer=None,
                             previous_outstanding=None, credit_amount=None,
                             updated_outstanding=None):
    name=str(restaurant or "Restaurant").strip() or "Restaurant"
    date=occurred_at.strftime("%d-%m-%Y %H:%M")
    summary=[]
    for line in list(lines or [])[:6]:
        item=str(line.get("name") or "Item").strip()
        quantity=natural_quantity(line.get("quantity") or "1")
        rate=line.get("unit_price")
        line_total=line.get("amount")
        detail=f"{quantity} x {item}"
        if rate is not None:detail+=f" @ {currency} {grouped_amount(rate)}"
        if line_total is not None:detail+=f" = {currency} {grouped_amount(line_total)}"
        summary.append(detail)
    if len(lines or [])>6:summary.append(f"+{len(lines)-6} more item(s)")
    parts=[name,f"Receipt: {number}",f"Date: {date}"]
    if customer:parts.append(f"Customer: {customer}")
    if summary:parts.extend(["Items:", *summary])
    if subtotal is not None:parts.append(f"Subtotal: {currency} {grouped_amount(subtotal)}")
    if discount is not None and Decimal(str(discount or 0)):parts.append(f"Discount: {currency} {grouped_amount(discount)}")
    if tax is not None and Decimal(str(tax or 0)):parts.append(f"Tax: {currency} {grouped_amount(tax)}")
    parts.append(f"Total: {currency} {grouped_amount(amount)}")
    allocations=list(payment_allocations or [])
    if allocations:
        parts.append("Payment:")
        for allocation in allocations:
            label=allocation.get("name") or allocation.get("method") or "Payment"
            reference=str(allocation.get("reference") or "").strip()
            detail=f"{label}: {currency} {grouped_amount(allocation.get('amount',0))}"
            if reference:detail+=f" (Ref: {reference})"
            parts.append(detail)
    if updated_outstanding is not None:
        if previous_outstanding is not None:parts.append(f"Previous Outstanding: {currency} {grouped_amount(previous_outstanding)}")
        if credit_amount is not None:parts.append(f"New Credit Sale: {currency} {grouped_amount(credit_amount)}")
        parts.append(f"Updated Outstanding: {currency} {grouped_amount(updated_outstanding)}")
    if public_url and str(public_url).startswith("https://") and "/public/receipts/" in str(public_url):
        parts.append("Receipt: "+str(public_url))
    return _finish(parts)


def balance_whatsapp_message(business, party_label, party_name, reference, occurred_at,
                             amount_label, amount, previous, remaining, currency):
    return _finish([business, f"Reference: {reference}",
                    f"Date: {occurred_at.strftime('%d-%m-%Y %H:%M')}",
                    f"{party_label}: {party_name}",
                    f"Previous Outstanding: {currency} {grouped_amount(previous)}",
                    f"{amount_label}: {currency} {grouped_amount(amount)}",
                    f"Remaining Outstanding: {currency} {grouped_amount(remaining)}"])


def refund_whatsapp_message(business, reference, occurred_at, amount, currency,
                            method, payment_reference=""):
    detail=f"Refund Method: {method}"
    if payment_reference:detail+=f" (Ref: {payment_reference})"
    return _finish([business, f"Refund: {reference}",
                    f"Date: {occurred_at.strftime('%d-%m-%Y %H:%M')}",
                    f"Refunded: {currency} {grouped_amount(amount)}", detail])
