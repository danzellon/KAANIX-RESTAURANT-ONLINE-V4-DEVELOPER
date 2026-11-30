"""Company-scoped payment-method policy and allocation validation."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MONEY=Decimal("0.01")
DEFAULT_METHODS=[
 {"code":"CASH","name":"Cash","category":"CASH","reference_required":False,"enabled":True,"sort_order":10},
 {"code":"CARD","name":"Credit Card","category":"CARD","reference_required":True,"enabled":True,"sort_order":20},
 {"code":"JAZZCASH","name":"JazzCash","category":"DIGITAL","reference_required":True,"enabled":True,"sort_order":30},
 {"code":"EASYPAISA","name":"Easypaisa","category":"DIGITAL","reference_required":True,"enabled":True,"sort_order":40},
]

def configured_methods(pos):
    rows=(pos or {}).get("payment_methods") or DEFAULT_METHODS
    seen=set();out=[]
    for raw in rows:
        code=str(raw.get("code") or "").strip().upper()
        if not code or code in seen or len(code)>30: continue
        seen.add(code);out.append({"code":code,"name":str(raw.get("name") or code).strip()[:80] or code,
          "category":str(raw.get("category") or "OTHER").strip().upper()[:20],
          "reference_required":bool(raw.get("reference_required")),"enabled":bool(raw.get("enabled",True)),
          "sort_order":int(raw.get("sort_order") or 0)})
    return sorted(out,key=lambda x:(x["sort_order"],x["name"].lower()))

POS_OPTIONS=(("CASH","Cash"),("CARD","Card"),("BANK","Bank"),("CREDIT","Credit / Udhar"),("JAZZCASH","JazzCash"),("EASYPAISA","Easypaisa"))

def pos_payment_options(pos):
    """Choices for the POS payment popup, matching what checkout accepts.

    Cash, Card and Credit use the single-method checkout contract. Wallets follow
    Payment Methods settings, as does Bank once a BANK method is configured.
    """
    configured={m["code"]:m for m in configured_methods(pos)}
    out=[]
    for code,name in POS_OPTIONS:
        method=configured.get(code)
        managed=code in {"JAZZCASH","EASYPAISA"} or (code=="BANK" and method is not None)
        available=not managed or bool(method and method["enabled"])
        out.append({"code":code,"name":name,"available":available,
          "reference_required":bool(managed and available and method["reference_required"])})
    return out

def configured_refund_methods(pos):
    """Enabled methods plus legacy refund choices retained for historical transactions."""
    rows=[m for m in configured_methods(pos) if m["enabled"] and m["code"]!="CUSTOMER_CREDIT"]
    seen={m["code"] for m in rows}
    for code,name,category in (("CASH","Cash","CASH"),("CARD","Card","CARD"),("BANK","Bank","BANK")):
        if code not in seen:rows.append({"code":code,"name":name,"category":category,"reference_required":code!="CASH","enabled":True,"sort_order":900})
    return rows

def validate_allocations(payload, methods, total):
    raw=payload.get("payment_allocations")
    if raw is None: raw=[{"method":payload.get("payment_method"),"amount":total,"reference":payload.get("reference","")}]
    if not isinstance(raw,list) or not raw or len(raw)>8: raise ValueError("Provide one to eight payment allocations")
    by_code={m["code"]:m for m in methods if m["enabled"]}
    rows=[]; allocated=Decimal("0")
    for item in raw:
        if not isinstance(item,dict): raise ValueError("Invalid payment allocation")
        code=str(item.get("method") or "").strip().upper(); method=by_code.get(code)
        if not method: raise ValueError("Payment method is unavailable")
        try: amount=Decimal(str(item.get("amount"))).quantize(MONEY,rounding=ROUND_HALF_UP)
        except (InvalidOperation,TypeError,ValueError): raise ValueError("Invalid payment amount")
        if amount<=0: raise ValueError("Payment amount must be positive")
        reference=str(item.get("reference") or "").strip()[:120]
        if method["reference_required"] and not reference: raise ValueError(method["name"]+" requires a reference")
        rows.append({"method":code,"method_name":method["name"],"category":method["category"],"amount":amount,"reference":reference})
        allocated+=amount
    if allocated!=total.quantize(MONEY): raise ValueError("Payment allocations must equal the final total")
    return rows
