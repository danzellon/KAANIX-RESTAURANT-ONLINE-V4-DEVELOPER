"""Transactional Cloud-originated POS sales, separate from device event sequencing."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .models import (CloudDrawerMovement, CloudPaymentAllocation, CloudPosSession, CloudSaleRequest, CloudUser, CloudUserBranch, CompanySettings,
                     CustomerLedgerEntry, FinancialLine, FinancialProjection, MasterProjection,
                     RestaurantProductProfileProjection,
                     RestaurantRecipeConfigIngredientProjection,
                     RestaurantRecipeConfigProjection, StockMovement)
from .customer_credit import ledger_balance
from .payment_methods import configured_methods, validate_allocations
from .discounts import calculate_discount
from .document_numbers import next_document_number
from .taxes import calculate_tax

MONEY = Decimal("0.01")
PAYMENTS = {"CASH", "CARD", "BANK", "CREDIT", "ONLINE", "CHEQUE", "LOAN"}
WRITE_ROLES = {"OWNER", "ADMIN", "MANAGER"}


class SaleValidationError(ValueError):
    pass


def _decimal(value, label):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise SaleValidationError(f"Invalid {label}")
    if not result.is_finite():
        raise SaleValidationError(f"Invalid {label}")
    return result


def _existing_result(session, company_id, key):
    request_row = session.scalar(select(CloudSaleRequest).where(
        CloudSaleRequest.company_id == company_id, CloudSaleRequest.idempotency_key == key))
    if not request_row:
        return None
    sale = session.scalar(select(FinancialProjection).where(
        FinancialProjection.company_id == company_id,
        FinancialProjection.entity_type == "SALE",
        FinancialProjection.global_id == request_row.sale_global_id))
    if not sale:
        raise RuntimeError("Idempotency record references a missing sale")
    return {"success": True, "already_completed": True, "sale_id": sale.id,
            "sale_global_id": sale.global_id, "invoice_number": sale.document_number,
            "grand_total": float(sale.amount)}


def create_cloud_sale(session, user, allowed_branch_ids, payload):
    """Validate and atomically project a Cloud sale without fabricating a device event."""
    if user.role not in WRITE_ROLES:
        raise PermissionError("This role cannot create sales")
    if not isinstance(payload, dict):
        raise SaleValidationError("JSON object required")
    key = str(payload.get("idempotency_key") or "").strip()
    if not key or len(key) > 100:
        raise SaleValidationError("Valid idempotency_key required")
    existing = _existing_result(session, user.company_id, key)
    if existing:
        return existing

    try:
        branch_id = int(payload.get("branch_id"))
    except (TypeError, ValueError):
        raise SaleValidationError("Valid branch required")
    if branch_id not in set(allowed_branch_ids):
        raise PermissionError("Branch is not permitted")
    raw_lines = payload.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines or len(raw_lines) > 200:
        raise SaleValidationError("Sale must contain 1 to 200 lines")

    requested = {}
    requested_discounts = {}
    for raw in raw_lines:
        if not isinstance(raw, dict):
            raise SaleValidationError("Invalid sale line")
        product_gid = str(raw.get("product_global_id") or "").strip()
        try:
            decimal_quantity = _decimal(raw.get("quantity"), "quantity")
            if decimal_quantity != decimal_quantity.to_integral_value():
                raise ValueError
            quantity = int(decimal_quantity)
        except (TypeError, ValueError, SaleValidationError):
            raise SaleValidationError("Quantity must be a whole number")
        if not product_gid or quantity < 1 or quantity > 10000:
            raise SaleValidationError("Quantity must be between 1 and 10000")
        line_discount_type = str(raw.get("discount_type") or "NONE").strip().upper()
        line_discount_value = raw.get("discount_value", 0)
        if product_gid in requested_discounts and requested_discounts[product_gid] != (line_discount_type, str(line_discount_value)):
            raise SaleValidationError("Duplicate product lines must use the same line discount")
        requested[product_gid] = requested.get(product_gid, 0) + quantity
        requested_discounts[product_gid] = (line_discount_type, str(line_discount_value))

    product_ids = sorted(requested)
    products = session.scalars(select(MasterProjection).where(
        MasterProjection.company_id == user.company_id,
        MasterProjection.entity_type == "PRODUCT",
        MasterProjection.global_id.in_(product_ids),
        MasterProjection.is_active.is_(True)).order_by(MasterProjection.global_id).with_for_update()).all()
    product_map = {row.global_id: row for row in products}
    if set(product_map) != set(product_ids):
        raise SaleValidationError("One or more products are unavailable")

    stock_rows = session.execute(select(StockMovement.product_global_id,
        func.coalesce(func.sum(StockMovement.quantity_delta), 0)).where(
        StockMovement.company_id == user.company_id,
        StockMovement.branch_id == branch_id,
        StockMovement.product_global_id.in_(product_ids)).group_by(StockMovement.product_global_id)).all()
    stock = {gid: Decimal(str(quantity)) for gid, quantity in stock_rows}
    restaurant_profiles = session.scalars(select(RestaurantProductProfileProjection).where(
        RestaurantProductProfileProjection.company_id == user.company_id,
        RestaurantProductProfileProjection.branch_id == branch_id,
        RestaurantProductProfileProjection.product_global_id.in_(product_ids),
        RestaurantProductProfileProjection.is_active.is_(True))).all()
    restaurant_profile_map = {row.product_global_id: row for row in restaurant_profiles}
    lines = []
    ingredient_requirements = {}
    subtotal = Decimal("0")
    line_discount_total = Decimal("0")
    for gid in product_ids:
        product = product_map[gid]
        quantity = requested[gid]
        profile = restaurant_profile_map.get(gid)
        inventory_mode = str((product.attributes or {}).get("inventory_mode") or
                             (profile.inventory_mode if profile else "STANDARD")).upper()
        recipe = None
        recipe_ingredients = []
        if inventory_mode == "MADE_TO_ORDER":
            recipe = session.scalar(select(RestaurantRecipeConfigProjection).where(
                RestaurantRecipeConfigProjection.company_id == user.company_id,
                RestaurantRecipeConfigProjection.branch_id == branch_id,
                RestaurantRecipeConfigProjection.finished_product_global_id == gid,
                RestaurantRecipeConfigProjection.is_active.is_(True)).with_for_update())
            if not recipe:
                raise SaleValidationError(f"Active recipe required for {product.name}")
            yield_quantity = _decimal(recipe.yield_quantity, "recipe yield")
            if yield_quantity <= 0:
                raise SaleValidationError(f"Invalid recipe yield for {product.name}")
            recipe_ingredients = session.scalars(select(RestaurantRecipeConfigIngredientProjection).where(
                RestaurantRecipeConfigIngredientProjection.recipe_projection_id == recipe.id)
                .order_by(RestaurantRecipeConfigIngredientProjection.sequence)).all()
            if not recipe_ingredients:
                raise SaleValidationError(f"Recipe ingredients required for {product.name}")
            for ingredient in recipe_ingredients:
                required = (_decimal(ingredient.quantity, "recipe ingredient quantity") *
                            Decimal(quantity) / yield_quantity)
                if required <= 0:
                    raise SaleValidationError(f"Invalid recipe ingredient quantity for {product.name}")
                ingredient_requirements[ingredient.product_global_id] = (
                    ingredient_requirements.get(ingredient.product_global_id, Decimal("0")) + required)
        else:
            available = stock.get(gid, Decimal("0"))
            if available < quantity:
                raise SaleValidationError(f"Insufficient stock for {product.name}")
        unit_price = _decimal((product.attributes or {}).get("selling_price", 0), "product price")
        if unit_price < 0:
            raise SaleValidationError("Invalid product price")
        line_total = (unit_price * quantity).quantize(MONEY, rounding=ROUND_HALF_UP)
        try:
            line_discount_type, line_discount_value, line_discount, line_net = calculate_discount(
                line_total, *requested_discounts[gid])
        except ValueError as exc:
            raise SaleValidationError(f"{product.name}: {exc}")
        subtotal += line_total
        line_discount_total += line_discount
        lines.append((product, quantity, unit_price, line_total, line_discount_type,
                      line_discount_value, line_discount, line_net,
                      inventory_mode, recipe, recipe_ingredients))

    if ingredient_requirements:
        ingredient_ids = sorted(ingredient_requirements)
        # Lock ingredient product rows in a deterministic order before checking stock.
        ingredient_products = session.scalars(select(MasterProjection).where(
            MasterProjection.company_id == user.company_id,
            MasterProjection.entity_type == "PRODUCT",
            MasterProjection.global_id.in_(ingredient_ids),
            MasterProjection.is_active.is_(True)).order_by(MasterProjection.global_id).with_for_update()).all()
        ingredient_map = {row.global_id: row for row in ingredient_products}
        if set(ingredient_map) != set(ingredient_ids):
            raise SaleValidationError("One or more recipe ingredients are unavailable")
        ingredient_stock_rows = session.execute(select(StockMovement.product_global_id,
            func.coalesce(func.sum(StockMovement.quantity_delta), 0)).where(
            StockMovement.company_id == user.company_id,
            StockMovement.branch_id == branch_id,
            StockMovement.product_global_id.in_(ingredient_ids))
            .group_by(StockMovement.product_global_id)).all()
        ingredient_stock = {gid: Decimal(str(quantity)) for gid, quantity in ingredient_stock_rows}
        for gid, required in ingredient_requirements.items():
            if ingredient_stock.get(gid, Decimal("0")) < required:
                raise SaleValidationError(f"Insufficient recipe stock for {ingredient_map[gid].name}")

    try:
        discount_type, discount_value, bill_discount_amount, net_before_tax = calculate_discount(
            subtotal - line_discount_total, payload.get("discount_type"), payload.get("discount_value", 0))
    except ValueError as exc:
        raise SaleValidationError(str(exc))

    settings=session.scalar(select(CompanySettings).where(CompanySettings.company_id==user.company_id))
    tax_amount,grand_total,tax_config=calculate_tax(settings.pos if settings else {},net_before_tax,"WALK_IN",branch_id)
    payment = str(payload.get("payment_method") or "CASH").upper()
    methods=configured_methods(settings.pos if settings else {})
    try:
        allocations=validate_allocations(payload,methods,grand_total)
    except ValueError as exc:
        # Preserve historical single-method APIs while requiring configured methods
        # whenever the new allocation contract is explicitly used.
        if "payment_allocations" in payload: raise SaleValidationError(str(exc))
        # A configured BANK method must keep its availability and reference rules.
        bank_configured=payment=="BANK" and any(m["code"]=="BANK" for m in methods)
        if payment not in PAYMENTS or bank_configured: raise SaleValidationError(str(exc))
        allocations=[{"method":payment,"method_name":payment.title(),"category":"CASH" if payment=="CASH" else "LEGACY","amount":grand_total,"reference":str(payload.get("reference") or "")[:120]}]
    payment=allocations[0]["method"] if len(allocations)==1 else "SPLIT"
    cash_total=sum((row["amount"] for row in allocations if row["category"]=="CASH"),Decimal("0"))
    customer = None
    customer_gid = str(payload.get("customer_global_id") or "").strip()
    if customer_gid:
        customer = session.scalar(select(MasterProjection).where(
            MasterProjection.company_id == user.company_id,
            MasterProjection.entity_type == "CUSTOMER",
            MasterProjection.global_id == customer_gid,
            MasterProjection.is_active.is_(True)).with_for_update())
        if not customer: raise SaleValidationError("Customer is not available")
    waiter = None
    waiter_id = payload.get("waiter_user_id")
    if waiter_id not in (None, ""):
        try: waiter_id = int(waiter_id)
        except (TypeError, ValueError): raise SaleValidationError("Invalid waiter")
        waiter = session.scalar(select(CloudUser).where(CloudUser.id==waiter_id,CloudUser.company_id==user.company_id,CloudUser.is_active.is_(True)))
        if not waiter or (waiter.role not in WRITE_ROLES|{"CASHIER","WAITER"} and waiter.permission_preset!="CASHIER"):
            raise SaleValidationError("Waiter is not available")
        if not waiter.all_branches and not session.scalar(select(CloudUserBranch.id).where(CloudUserBranch.user_id==waiter.id,CloudUserBranch.branch_id==branch_id)):
            raise SaleValidationError("Waiter is not available for this branch")
    if payment == "CREDIT" and customer is None:
        raise SaleValidationError("A customer is required for a credit sale")
    if payment == "CREDIT":
        attributes = dict(customer.attributes or {})
        outstanding = ledger_balance(session,user.company_id,customer.global_id)
        credit_limit = _decimal(attributes.get("credit_limit", 0), "credit limit")
        if credit_limit > 0 and outstanding + grand_total > credit_limit:
            raise SaleValidationError("Customer credit limit would be exceeded")
    # Every cashier-originated sale belongs to one active drawer session.  The
    # optional public ID is captured by offline-capable browsers so a queued
    # sale cannot reconcile into a newly opened or already closed session.
    cash_session = session.scalar(select(CloudPosSession).where(
        CloudPosSession.company_id == user.company_id,
        CloudPosSession.branch_id == branch_id,
        CloudPosSession.open_user_id == user.id,
        CloudPosSession.status == "OPEN").with_for_update())
    if not cash_session:
        raise SaleValidationError("Open your POS session before completing a sale")
    session_public_id = str(payload.get("pos_session_id") or "").strip()
    if session_public_id:
        try: session_public_id = str(uuid.UUID(session_public_id))
        except (ValueError, AttributeError): raise SaleValidationError("Invalid POS session identity")
        if session_public_id != cash_session.public_id:
            raise SaleValidationError("POS session changed; reconnect before synchronizing this sale")

    client_sale_id = str(payload.get("client_sale_id") or "").strip()
    if client_sale_id:
        try: sale_gid = str(uuid.UUID(client_sale_id))
        except (ValueError, AttributeError): raise SaleValidationError("Invalid client_sale_id")
    else:
        sale_gid = str(uuid.uuid4())
    terminal_id = str(payload.get("terminal_id") or "").strip()
    if terminal_id:
        try: terminal_id = str(uuid.UUID(terminal_id))
        except (ValueError, AttributeError): raise SaleValidationError("Invalid terminal_id")
    client_created_at = str(payload.get("client_created_at") or "")[:40]
    now = datetime.now(timezone.utc)
    request_row = CloudSaleRequest(company_id=user.company_id, user_id=user.id,
        idempotency_key=key, sale_global_id=sale_gid, created_at_utc=now)
    session.add(request_row)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        duplicate = _existing_result(session, user.company_id, key)
        if duplicate: return duplicate
        raise
    invoice = next_document_number(session,user.company_id,branch_id,"QUICK_SALE","SALE-")

    projected_lines = []
    ingredient_effect_sources = {}
    running_discount = Decimal("0")
    discount_basis = subtotal - line_discount_total
    for index, (product, quantity, unit_price, line_total, line_discount_type,
                line_discount_value, item_discount, line_net, inventory_mode, recipe,
                recipe_ingredients) in enumerate(lines):
        bill_share = bill_discount_amount - running_discount if index == len(lines) - 1 else (
            bill_discount_amount * line_net / discount_basis).quantize(MONEY, rounding=ROUND_HALF_UP) if discount_basis else Decimal("0")
        running_discount += bill_share
        line_discount = item_discount + bill_share
        net = line_total - line_discount
        # Freeze cost at sale time. Reports must never re-cost historical sales
        # from the product's mutable current purchase price.
        unit_cost = _decimal((product.attributes or {}).get("purchase_price", 0), "purchase price").quantize(MONEY, rounding=ROUND_HALF_UP)
        cost_amount = (unit_cost * quantity).quantize(MONEY, rounding=ROUND_HALF_UP)
        line_gid = str(uuid.uuid4())
        line_data = {"line_global_id": line_gid, "product_global_id": product.global_id,
            "product_name": product.name, "quantity": quantity, "unit_price": str(unit_price),
            "line_discount_type": line_discount_type, "line_discount_value": str(line_discount_value),
            "line_item_discount": str(item_discount), "bill_discount_share": str(bill_share),
            "line_discount": str(line_discount), "net_amount": str(net),
            "quantity_step": str((product.attributes or {}).get("quantity_step") or ("0.0001" if (product.attributes or {}).get("allow_fractional") else "1")),
            "historical_unit_cost": str(unit_cost), "cost_amount": str(cost_amount),
            "inventory_mode_at_sale": inventory_mode,
            "recipe_global_id": recipe.recipe_global_id if recipe else None,
            "recipe_revision_event_id": recipe.revision_event_id if recipe else None}
        projected_lines.append(line_data)
        session.add(FinancialLine(company_id=user.company_id, parent_type="SALE", parent_global_id=sale_gid,
            line_global_id=line_gid, product_global_id=product.global_id, quantity=quantity, amount=net, data=line_data))
        if inventory_mode == "MADE_TO_ORDER":
            yield_quantity = _decimal(recipe.yield_quantity, "recipe yield")
            for ingredient in recipe_ingredients:
                required = (_decimal(ingredient.quantity, "recipe ingredient quantity") *
                            Decimal(quantity) / yield_quantity)
                ingredient_effect_sources.setdefault(ingredient.product_global_id, []).append({
                    "sale_line_global_id":line_gid,
                    "finished_product_global_id":product.global_id,
                    "recipe_global_id":recipe.recipe_global_id,
                    "recipe_revision_event_id":recipe.revision_event_id,
                    "quantity":str(required)})
        else:
            session.add(StockMovement(company_id=user.company_id, branch_id=branch_id,
                event_id=sale_gid, product_global_id=product.global_id, movement_type="CLOUD_SALE",
                quantity_delta=-quantity, occurred_at_utc=now,
                metadata_json={"source":"CLOUD_POS", "sale_global_id":sale_gid,
                "sale_line_global_id":line_gid, "inventory_mode_at_sale":inventory_mode,
                "cloud_user_id":user.id}))

    # A sale may contain multiple MTO menu items that share an ingredient.  Emit
    # one deterministic stock effect per ingredient so the database uniqueness
    # constraint remains the exactly-once guard for the whole sale.
    for ingredient_gid, required in ingredient_requirements.items():
        session.add(StockMovement(company_id=user.company_id, branch_id=branch_id,
            event_id=sale_gid, product_global_id=ingredient_gid,
            movement_type="MTO_RECIPE_CONSUMPTION", quantity_delta=-required,
            occurred_at_utc=now, metadata_json={"source":"CLOUD_POS",
            "sale_global_id":sale_gid, "sources":ingredient_effect_sources[ingredient_gid],
            "cloud_user_id":user.id}))

    projection = {"invoice_global_id": sale_gid, "invoice_number": invoice,
        "business_date": now.date().isoformat(), "payment_method": payment,
        "payment_allocations":[{"method":x["method"],"name":x["method_name"],"category":x["category"],"amount":str(x["amount"]),"reference":x["reference"]} for x in allocations],
        "customer_global_id": customer.global_id if customer else None,
        "customer_name": customer.name if customer else "Walk-in Customer",
        "customer_phone": ((customer.attributes or {}).get("mobile") or (customer.attributes or {}).get("phone") or (customer.attributes or {}).get("contact", "")) if customer else "",
        "waiter_user_id": waiter.id if waiter else None,
        "waiter_name": waiter.display_name if waiter else "",
        "notes": str(payload.get("notes") or "")[:500], "subtotal": str(subtotal),
        "discount_type": discount_type, "discount_value": str(discount_value),
        "line_discount_amount": str(line_discount_total), "bill_discount_amount": str(bill_discount_amount),
        "discount_amount": str(line_discount_total + bill_discount_amount),
        "tax_name":tax_config["name"],"tax_rate":str(tax_config["rate"]),"tax_inclusive":tax_config["inclusive"],"tax_amount":str(tax_amount),"net_total":str(grand_total),
        "source": "CLOUD_POS", "created_by_cloud_user_id": user.id,
        "created_by_cloud_user": user.display_name, "lines": projected_lines}
    projection.update({"terminal_id": terminal_id or None, "client_created_at": client_created_at or None,
                       "pos_session_id": cash_session.public_id})
    sale = FinancialProjection(company_id=user.company_id, branch_id=branch_id, entity_type="SALE",
        global_id=sale_gid, status="ACTIVE", document_number=invoice, amount=grand_total,
        projection=projection, updated_at_utc=now)
    session.add(sale)
    for number, allocation in enumerate(allocations,1):
        session.add(CloudPaymentAllocation(company_id=user.company_id,branch_id=branch_id,
            source_type="QUICK_SALE",source_global_id=sale_gid,allocation_number=number,
            method_code=allocation["method"],method_name=allocation["method_name"],
            category=allocation["category"],amount=allocation["amount"],reference=allocation["reference"],created_at_utc=now))
    if cash_total:
        source_key = "QUICK_SALE_CASH:" + sale_gid
        cash_session.expected_cash = Decimal(str(cash_session.expected_cash)) + cash_total
        session.add(CloudDrawerMovement(company_id=user.company_id, branch_id=branch_id,
            session_id=cash_session.id, public_id=str(uuid.uuid4()), source_key=source_key,
            movement_kind="QUICK_SALE_CASH", direction="IN", amount=cash_total,
            reason="Cash sale " + invoice, source_global_id=sale_gid,
            recorded_by_user_id=user.id, occurred_at_utc=now))
    if payment == "CREDIT":
        session.add(CustomerLedgerEntry(company_id=user.company_id,branch_id=branch_id,
            customer_global_id=customer.global_id,entry_type="CREDIT_SALE",reference=invoice,
            description="Credit / Udhar sale",debit=grand_total,credit=0,payment_method="CREDIT",
            notes=str(payload.get("notes") or "")[:1000],occurred_at_utc=now,created_at_utc=now,
            created_by_user_id=user.id))
    session.commit()
    return {"success": True, "already_completed": False, "sale_id": sale.id,
            "sale_global_id": sale_gid, "invoice_number": invoice, "grand_total": float(grand_total)}
