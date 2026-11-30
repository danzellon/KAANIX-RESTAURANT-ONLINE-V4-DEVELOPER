from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, select, func

from .models import (FinancialLine, FinancialProjection, MasterProjection,
                     RestaurantTableConfigConflict, RestaurantTableConfigProjection,
                     RestaurantFloorConfigConflict, RestaurantFloorConfigProjection,
                      RestaurantCustomerProfileConflict, RestaurantCustomerProfileProjection,
                       RestaurantProductProfileConflict, RestaurantProductProfileProjection,
                       RestaurantUomConfigConflict, RestaurantUomConfigProjection,
                       RestaurantUomConversionConflict, RestaurantUomConversionProjection,
                        RestaurantRecipeConfigConflict, RestaurantRecipeConfigIngredientProjection,
                        RestaurantRecipeConfigProjection,
                       RestaurantWarehouseConfigConflict, RestaurantWarehouseConfigProjection,
                        RestaurantItemTypeConfigConflict, RestaurantItemTypeConfigProjection,
                        RestaurantProductItemTypeRelationConflict, RestaurantProductItemTypeRelationProjection,
                          RestaurantVendorProfileConflict, RestaurantVendorProfileProjection,
                          RestaurantExpenseFact, RestaurantExpenseProjection,
                          RestaurantQuickSaleProjection, RestaurantQuickSaleLineProjection,
                          RestaurantQuickSaleInventoryEffectProjection,
                          RestaurantQuickSaleReturnProjection, RestaurantQuickSaleReturnLineProjection,
                          RestaurantQuickSaleReturnInventoryEffectProjection,
                           RestaurantQuickSaleVoidProjection, RestaurantQuickSaleVoidInventoryEffectProjection,
                           RestaurantQuickSaleRefundProjection, RestaurantQuickSaleRefundDrawerEffectProjection,
                           RestaurantQuickSaleCorrectionProjection,
                           RestaurantDineInOrderProjection, RestaurantDineInPlacementProjection,
                           RestaurantDineInPlacementLineProjection, RestaurantDineInPlacementInventoryEffectProjection,
                           RestaurantDineInBillProjection, RestaurantDineInBillLineProjection,
                           RestaurantDineInPaymentProjection, RestaurantDineInPaymentReversalProjection,
                           RestaurantDineInCancellationProjection,
                           RestaurantDineInCancellationInventoryEffectProjection,
                           RestaurantDineInSettlementProjection,
                           RestaurantDineInRefundProjection, RestaurantDineInCorrectionProjection,
                            RestaurantInventoryOperationProjection, RestaurantInventoryEffectProjection,
                            RestaurantPurchaseProjection, RestaurantPurchaseFactProjection,
                            RestaurantPurchaseInventoryEffectProjection, RestaurantPurchasePayableEffectProjection,
                             RestaurantVendorPaymentProjection, RestaurantVendorPaymentAllocationProjection,
                             RestaurantCustomerPaymentProjection, RestaurantCustomerPaymentAllocationProjection,
                             RestaurantPosSessionProjection, RestaurantDrawerMovementProjection,
                             StockMovement, now_utc)


MASTER_TYPES = {
    "PRODUCT_CREATED": ("PRODUCT", True), "PRODUCT_UPDATED": ("PRODUCT", True),
    "PRODUCT_ARCHIVED": ("PRODUCT", False), "PRODUCT_REACTIVATED": ("PRODUCT", True),
    "CUSTOMER_CREATED": ("CUSTOMER", True), "CUSTOMER_UPDATED": ("CUSTOMER", True),
    "CUSTOMER_ARCHIVED": ("CUSTOMER", False), "CUSTOMER_REACTIVATED": ("CUSTOMER", True),
    "VENDOR_CREATED": ("VENDOR", True), "VENDOR_UPDATED": ("VENDOR", True),
    "VENDOR_ARCHIVED": ("VENDOR", False), "VENDOR_REACTIVATED": ("VENDOR", True),
}
FINANCIAL_TYPES = {
    "SALE_CREATED", "SALE_RETURNED", "SALE_VOIDED", "SALE_CORRECTED",
    "CUSTOMER_PAYMENT_CREATED", "PURCHASE_CREATED", "PURCHASE_UPDATED",
    "PURCHASE_CANCELLED", "VENDOR_PAYMENT_CREATED", "EXPENSE_CREATED",
    "EXPENSE_VOIDED", "EXPENSE_CORRECTED", "STOCK_ADJUSTED",
    "LOAN_CREATED", "LOAN_PAYMENT_CREATED", "LOAN_VOIDED",
}
SUPPORTED_VERSIONS = {event: {1} for event in set(MASTER_TYPES) | (FINANCIAL_TYPES - {"PURCHASE_UPDATED", "SALE_VOIDED", "LOAN_VOIDED"})}
SUPPORTED_VERSIONS.update({"PURCHASE_UPDATED": {2}, "SALE_VOIDED": {2}, "LOAN_VOIDED": {2}})
SUPPORTED_VERSIONS["RESTAURANT_TABLE_CONFIG_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_FLOOR_CONFIG_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_CUSTOMER_PROFILE_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_PRODUCT_PROFILE_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_UOM_CONFIG_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_UOM_CONVERSION_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_RECIPE_CONFIG_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_WAREHOUSE_CONFIG_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_ITEM_TYPE_CONFIG_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_PRODUCT_ITEM_TYPE_RELATION_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_VENDOR_PROFILE_UPSERT"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_PURCHASE_RECEIVED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_PURCHASE_CORRECTED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_PURCHASE_CANCELLED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_VENDOR_PAYMENT_RECORDED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_CUSTOMER_PAYMENT_RECORDED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_POS_SESSION_OPENED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_POS_SESSION_CLOSED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_POS_DRAWER_MOVEMENT_RECORDED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_EXPENSE_CREATED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_EXPENSE_VOIDED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_EXPENSE_CORRECTED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_QUICK_SALE_COMPLETED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_QUICK_SALE_RETURNED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_QUICK_SALE_VOIDED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_QUICK_SALE_REFUND_RECORDED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_QUICK_SALE_CORRECTED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_DINE_IN_PLACEMENT_COMMITTED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_DINE_IN_BILL_ISSUED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_DINE_IN_PAYMENT_RECORDED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_DINE_IN_PAYMENT_REVERSED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_DINE_IN_CANCELLATION_APPROVED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_DINE_IN_SETTLED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_DINE_IN_REFUND_RECORDED"] = {1}
SUPPORTED_VERSIONS["RESTAURANT_DINE_IN_CORRECTED"] = {1}
for _inventory_event in (
    "RESTAURANT_INVENTORY_ADJUSTMENT_COMMITTED", "RESTAURANT_INVENTORY_TRANSFER_COMMITTED",
    "RESTAURANT_INVENTORY_DAMAGE_RECORDED", "RESTAURANT_INVENTORY_COUNT_RECONCILED",
    "RESTAURANT_KITCHEN_PRODUCTION_COMMITTED", "RESTAURANT_KITCHEN_WASTAGE_RECORDED",
):
    SUPPORTED_VERSIONS[_inventory_event] = {1}

TABLE_CONFIG_FIELDS = frozenset((
    "table_global_id", "floor_global_id", "table_code", "name", "seats",
    "sort_order", "is_active", "updated_at_utc",
))
FLOOR_CONFIG_FIELDS = frozenset(("floor_global_id", "name", "sort_order", "is_active", "updated_at_utc"))
CUSTOMER_PROFILE_FIELDS = frozenset(("customer_global_id", "name", "contact", "email", "address", "is_active", "updated_at_utc"))
PRODUCT_PROFILE_FIELDS = frozenset(("product_global_id", "name", "sku", "barcode", "barcode_type", "category", "selling_price", "is_menu_item", "is_kitchen_item", "menu_display_name", "menu_sequence", "inventory_mode", "is_active", "updated_at_utc"))
UOM_CONFIG_FIELDS = frozenset(("uom_global_id", "name", "code", "dimension", "is_active", "updated_at_utc"))
UOM_CONVERSION_FIELDS = frozenset(("conversion_global_id", "from_uom_global_id", "to_uom_global_id", "factor", "product_global_id", "is_active", "updated_at_utc"))
RECIPE_CONFIG_FIELDS = frozenset(("recipe_global_id", "name", "finished_product_global_id", "yield_quantity", "yield_uom_global_id", "mode", "is_active", "ingredients", "updated_at_utc"))
WAREHOUSE_CONFIG_FIELDS = frozenset(("warehouse_global_id", "name", "code", "is_active", "is_default", "updated_at_utc"))
ITEM_TYPE_CONFIG_FIELDS = frozenset(("item_type_global_id", "name", "description", "is_active", "updated_at_utc"))
PRODUCT_ITEM_TYPE_RELATION_FIELDS = frozenset(("product_global_id", "item_type_global_id", "updated_at_utc"))
VENDOR_PROFILE_FIELDS = frozenset(("vendor_global_id", "name", "contact", "address", "is_active", "updated_at_utc"))
EXPENSE_CREATED_FIELDS = frozenset(("expense_global_id", "category", "description", "amount", "payment_method", "expense_date", "created_at_utc", "corrects_expense_global_id"))
EXPENSE_VOIDED_FIELDS = frozenset(("expense_global_id", "voided_at_utc", "void_reason", "replacement_expense_global_id"))
EXPENSE_CORRECTED_FIELDS = frozenset(("original_expense_global_id", "replacement_expense_global_id", "correction_reason", "corrected_at_utc"))
QUICK_SALE_COMPLETED_FIELDS = frozenset((
    "sale_global_id", "invoice_number", "source", "completed_at_utc", "customer_global_id",
    "payment_method", "subtotal", "discount_type", "discount_value", "discount_amount",
    "net_total", "lines", "inventory_effects",
))
QUICK_SALE_LINE_FIELDS = frozenset((
    "sale_line_global_id", "product_global_id", "warehouse_global_id", "quantity", "unit_price",
    "unit_cost", "line_discount", "net_amount", "inventory_mode_at_sale",
))
QUICK_SALE_EFFECT_FIELDS = frozenset((
    "effect_key", "source_sale_line_global_id", "warehouse_global_id", "product_global_id",
    "quantity_delta", "effect_kind", "recipe_global_id", "recipe_version_number",
))
QUICK_SALE_RETURNED_FIELDS = frozenset((
    "return_global_id", "original_sale_global_id", "source", "returned_at_utc", "lines", "inventory_effects",
))
QUICK_SALE_RETURN_LINE_FIELDS = frozenset((
    "original_sale_line_global_id", "product_global_id", "warehouse_global_id", "quantity", "return_amount",
    "inventory_mode_at_sale", "reason",
))
QUICK_SALE_RETURN_EFFECT_FIELDS = frozenset((
    "effect_key", "source_sale_line_global_id", "warehouse_global_id", "product_global_id",
    "quantity_delta", "effect_kind",
))
QUICK_SALE_VOIDED_FIELDS = frozenset((
    "void_global_id", "original_sale_global_id", "source", "voided_at_utc", "reason", "inventory_effects",
))
QUICK_SALE_VOID_STOCK_EFFECT_FIELDS = frozenset((
    "effect_key", "source_sale_line_global_id", "product_global_id", "warehouse_global_id", "quantity_delta",
    "effect_kind", "inventory_mode_at_sale",
))
QUICK_SALE_VOID_MTO_EFFECT_FIELDS = frozenset((
    "effect_key", "source_sale_line_global_id", "product_global_id", "warehouse_global_id", "quantity_delta",
    "effect_kind", "inventory_mode_at_sale", "recipe_global_id", "recipe_version_number",
))
QUICK_SALE_REFUND_FIELDS = frozenset(("refund_global_id","original_sale_global_id","related_return_global_id","related_void_global_id","refund_method","amount","external_reference","refunded_at_utc","drawer_effect"))
QUICK_SALE_CORRECTED_FIELDS = frozenset(("correction_global_id", "original_sale_global_id", "replacement_sale_global_id",
                                        "reason", "corrected_at_utc", "original_total", "replacement_total",
                                        "settlement_difference"))
DINE_IN_PLACEMENT_FIELDS = frozenset(("placement_global_id", "order_global_id", "floor_global_id", "table_global_id",
                                      "warehouse_global_id", "revision", "committed_at_utc", "placed_lines", "inventory_effects"))
DINE_IN_PLACED_LINE_FIELDS = frozenset(("order_line_global_id", "product_global_id", "quantity_placed", "inventory_mode_at_placement"))
DINE_IN_PLACEMENT_EFFECT_FIELDS = frozenset(("effect_key", "source_order_line_global_id", "warehouse_global_id",
                                               "product_global_id", "quantity_delta", "effect_kind",
                                                "inventory_mode_at_placement", "recipe_global_id", "recipe_version_global_id"))
DINE_IN_BILL_FIELDS = frozenset(("bill_global_id", "order_global_id", "floor_global_id", "table_global_id", "customer_global_id", "bill_number", "issued_at_utc", "lines", "subtotal", "discount_amount", "tax_amount", "total_amount"))
DINE_IN_BILL_LINE_FIELDS = frozenset(("bill_line_global_id", "source_order_line_global_id", "product_global_id", "item_name", "quantity", "unit_price", "line_total"))
DINE_IN_PAYMENT_FIELDS = frozenset(("payment_global_id", "bill_global_id", "order_global_id", "split_global_id", "customer_global_id", "payment_method", "amount", "external_reference", "pos_session_global_id", "paid_at_utc", "drawer_effect"))
DINE_IN_REVERSAL_FIELDS = frozenset(("payment_reversal_global_id", "payment_global_id", "bill_global_id", "order_global_id", "payment_method", "amount", "reversed_at_utc", "reason", "drawer_effect"))
DINE_IN_CANCELLATION_FIELDS = frozenset(("cancellation_global_id", "order_global_id", "source_order_line_global_id", "source_placement_global_id", "product_global_id", "quantity", "inventory_mode_at_placement", "disposition", "reason", "preparation_state_at_approval", "approved_at_utc", "inventory_effects"))
DINE_IN_CANCELLATION_EFFECT_FIELDS = frozenset(("effect_key", "effect_type", "source_placement_global_id", "source_order_line_global_id", "product_global_id", "warehouse_global_id", "inventory_mode", "quantity_delta"))
DINE_IN_SETTLEMENT_FIELDS = frozenset(("settlement_global_id", "order_global_id", "bill_global_id", "floor_global_id", "table_global_id", "settled_at_utc", "kitchen_override_used", "kitchen_override_reason"))
DINE_IN_REFUND_FIELDS = frozenset(("refund_global_id", "order_global_id", "bill_global_id", "payment_global_id", "split_global_id", "customer_global_id", "refund_method", "amount", "external_reference", "pos_session_global_id", "reason", "refunded_at_utc"))
DINE_IN_CORRECTION_FIELDS = frozenset(("correction_global_id", "order_global_id", "bill_global_id", "original_total", "corrected_total", "settlement_difference", "customer_credit_payment_global_id", "receivable_adjustment_global_id", "reason", "corrected_at_utc"))


class RetryableDependencyError(Exception):
    """The source fact is valid but its immutable parent has not arrived yet."""


def _floor_config_payload(event):
    if str(event.entity_type) != "RESTAURANT_FLOOR": raise ValueError("Floor configuration entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != FLOOR_CONFIG_FIELDS: raise ValueError("Floor configuration payload does not match contract v1")
    try:
        floor_global_id = str(UUID(str(payload["floor_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError): raise ValueError("Floor configuration identity or revision is invalid")
    if revision.tzinfo is None or str(event.entity_global_id) != floor_global_id: raise ValueError("Floor configuration entity identity is invalid")
    name = str(payload["name"] or "").strip()
    if not name or len(name) > 200 or isinstance(payload["sort_order"], bool): raise ValueError("Floor configuration values are invalid")
    try: sort_order = int(payload["sort_order"])
    except (TypeError, ValueError): raise ValueError("Floor configuration values are invalid")
    if sort_order < -1000000 or sort_order > 1000000 or not isinstance(payload["is_active"], bool): raise ValueError("Floor configuration values are invalid")
    return {"floor_global_id": floor_global_id, "name": name, "sort_order": sort_order,
            "is_active": payload["is_active"], "updated_at_utc": revision.astimezone(timezone.utc)}


def _customer_profile_payload(event):
    if str(event.entity_type) != "RESTAURANT_CUSTOMER_PROFILE":
        raise ValueError("Customer profile entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != CUSTOMER_PROFILE_FIELDS:
        raise ValueError("Customer profile payload does not match contract v1")
    try:
        customer_global_id = str(UUID(str(payload["customer_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Customer profile identity or revision is invalid")
    if revision.tzinfo is None or str(event.entity_global_id) != customer_global_id:
        raise ValueError("Customer profile entity identity is invalid")
    name = str(payload["name"] or "").strip()
    contact = str(payload["contact"] or "").strip()
    email = str(payload["email"] or "").strip()
    address = str(payload["address"] or "").strip()
    if not name or len(name) > 120 or len(contact) > 80 or len(email) > 320 or len(address) > 5000:
        raise ValueError("Customer profile values are invalid")
    if not isinstance(payload["is_active"], bool):
        raise ValueError("Customer profile active state is invalid")
    return {
        "customer_global_id": customer_global_id, "name": name, "contact": contact, "email": email,
        "address": address, "is_active": payload["is_active"],
        "updated_at_utc": revision.astimezone(timezone.utc),
    }


def _product_profile_payload(event):
    if str(event.entity_type) != "RESTAURANT_PRODUCT_PROFILE":
        raise ValueError("Product profile entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != PRODUCT_PROFILE_FIELDS:
        raise ValueError("Product profile payload does not match contract v1")
    try:
        product_global_id = str(UUID(str(payload["product_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
        selling_price = Decimal(str(payload["selling_price"])).quantize(Decimal("0.01"))
    except (TypeError, ValueError, AttributeError, ArithmeticError):
        raise ValueError("Product profile identity, price, or revision is invalid")
    if revision.tzinfo is None or str(event.entity_global_id) != product_global_id:
        raise ValueError("Product profile entity identity is invalid")
    values = {key: str(payload[key] or "").strip() for key in ("name", "sku", "barcode", "barcode_type", "category", "menu_display_name", "inventory_mode")}
    if not values["name"] or len(values["name"]) > 250 or any(len(values[key]) > 250 for key in ("sku", "barcode", "category", "menu_display_name")) or len(values["barcode_type"]) > 40 or len(values["inventory_mode"]) > 40:
        raise ValueError("Product profile text values are invalid")
    if selling_price < 0 or selling_price > Decimal("9999999999999999.99") or isinstance(payload["menu_sequence"], bool):
        raise ValueError("Product profile numeric values are invalid")
    try:
        menu_sequence = int(payload["menu_sequence"])
    except (TypeError, ValueError):
        raise ValueError("Product profile numeric values are invalid")
    if menu_sequence < -1000000 or menu_sequence > 1000000 or any(not isinstance(payload[key], bool) for key in ("is_menu_item", "is_kitchen_item", "is_active")):
        raise ValueError("Product profile values are invalid")
    return {"product_global_id": product_global_id, **values, "selling_price": selling_price,
            "is_menu_item": payload["is_menu_item"], "is_kitchen_item": payload["is_kitchen_item"],
            "menu_sequence": menu_sequence, "is_active": payload["is_active"],
            "updated_at_utc": revision.astimezone(timezone.utc)}


def _uom_config_payload(event):
    if str(event.entity_type) != "UOM":
        raise ValueError("UOM configuration entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != UOM_CONFIG_FIELDS:
        raise ValueError("UOM configuration payload does not match contract v1")
    try:
        uom_global_id = str(UUID(str(payload["uom_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("UOM configuration identity or revision is invalid")
    if revision.tzinfo is None or str(event.entity_global_id) != uom_global_id:
        raise ValueError("UOM configuration entity identity is invalid")
    name = str(payload["name"] or "").strip()
    code = str(payload["code"] or "").strip()
    dimension = str(payload["dimension"] or "").strip().upper()
    if (not name or not code or len(name) > 120 or len(code) > 80 or
            dimension not in ("WEIGHT", "VOLUME", "COUNT", "CUSTOM") or
            not isinstance(payload["is_active"], bool)):
        raise ValueError("UOM configuration values are invalid")
    return {"uom_global_id": uom_global_id, "name": name, "code": code,
            "dimension": dimension, "is_active": payload["is_active"],
            "updated_at_utc": revision.astimezone(timezone.utc)}


def _uom_conversion_payload(event):
    if str(event.entity_type) != "UOM_CONVERSION":
        raise ValueError("UOM conversion entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != UOM_CONVERSION_FIELDS:
        raise ValueError("UOM conversion payload does not match contract v1")
    try:
        conversion_global_id = str(UUID(str(payload["conversion_global_id"])))
        from_uom_global_id = str(UUID(str(payload["from_uom_global_id"])))
        to_uom_global_id = str(UUID(str(payload["to_uom_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
        factor = Decimal(str(payload["factor"]))
    except (TypeError, ValueError, AttributeError, ArithmeticError):
        raise ValueError("UOM conversion identity, factor, or revision is invalid")
    if (revision.tzinfo is None or str(event.entity_global_id) != conversion_global_id or
            conversion_global_id in (from_uom_global_id, to_uom_global_id) or
            from_uom_global_id == to_uom_global_id or not factor.is_finite() or factor <= 0 or
            factor > Decimal("999999999999999999.999999")):
        raise ValueError("UOM conversion values are invalid")
    product_global_id = payload["product_global_id"]
    if product_global_id is not None:
        try:
            product_global_id = str(UUID(str(product_global_id)))
        except (TypeError, ValueError, AttributeError):
            raise ValueError("UOM conversion product identity is invalid")
    if not isinstance(payload["is_active"], bool):
        raise ValueError("UOM conversion active state is invalid")
    return {"conversion_global_id": conversion_global_id, "from_uom_global_id": from_uom_global_id,
            "to_uom_global_id": to_uom_global_id, "factor": str(payload["factor"]),
            "product_global_id": product_global_id, "is_active": payload["is_active"],
            "updated_at_utc": revision.astimezone(timezone.utc)}


def _recipe_config_payload(event):
    if str(event.entity_type) != "RECIPE":
        raise ValueError("Recipe configuration entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != RECIPE_CONFIG_FIELDS:
        raise ValueError("Recipe configuration payload does not match contract v1")
    try:
        recipe_global_id = str(UUID(str(payload["recipe_global_id"])))
        finished_product_global_id = str(UUID(str(payload["finished_product_global_id"])))
        yield_uom_global_id = str(UUID(str(payload["yield_uom_global_id"])))
        yield_quantity = Decimal(str(payload["yield_quantity"]))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError, ArithmeticError):
        raise ValueError("Recipe configuration identity, yield, or revision is invalid")
    name = str(payload["name"] or "").strip(); mode = str(payload["mode"] or "").upper()
    if (revision.tzinfo is None or str(event.entity_global_id) != recipe_global_id or not name or len(name) > 250 or
            mode not in ("BATCH", "MADE_TO_ORDER") or not isinstance(payload["is_active"], bool) or
            not yield_quantity.is_finite() or yield_quantity <= 0 or
            yield_quantity > Decimal("999999999999999999.999999") or not isinstance(payload["ingredients"], list) or
            not payload["ingredients"]):
        raise ValueError("Recipe configuration values are invalid")
    ingredients = []; seen_products = set(); expected_sequence = 0
    for line in payload["ingredients"]:
        if not isinstance(line, dict) or set(line) != {"product_global_id", "quantity", "uom_global_id", "sequence"}:
            raise ValueError("Recipe ingredient payload does not match contract v1")
        try:
            product_global_id = str(UUID(str(line["product_global_id"])))
            uom_global_id = str(UUID(str(line["uom_global_id"])))
            quantity = Decimal(str(line["quantity"])); sequence = int(line["sequence"])
        except (TypeError, ValueError, AttributeError, ArithmeticError):
            raise ValueError("Recipe ingredient identity or quantity is invalid")
        if (not quantity.is_finite() or quantity <= 0 or quantity > Decimal("999999999999999999.999999") or
                sequence != expected_sequence or product_global_id == finished_product_global_id or
                product_global_id in seen_products):
            raise ValueError("Recipe ingredient values are invalid")
        seen_products.add(product_global_id); expected_sequence += 1
        ingredients.append({"product_global_id": product_global_id, "quantity": str(quantity),
                            "uom_global_id": uom_global_id, "sequence": sequence})
    return {"recipe_global_id": recipe_global_id, "name": name,
            "finished_product_global_id": finished_product_global_id, "yield_quantity": str(yield_quantity),
            "yield_uom_global_id": yield_uom_global_id, "mode": mode, "is_active": payload["is_active"],
            "ingredients": ingredients, "updated_at_utc": revision.astimezone(timezone.utc)}


def _warehouse_config_payload(event):
    if str(event.entity_type) != "WAREHOUSE":
        raise ValueError("Warehouse configuration entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != WAREHOUSE_CONFIG_FIELDS:
        raise ValueError("Warehouse configuration payload does not match contract v1")
    try:
        warehouse_global_id = str(UUID(str(payload["warehouse_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Warehouse configuration identity or revision is invalid")
    name = str(payload["name"] or "").strip(); code = str(payload["code"] or "").strip().upper()
    if (revision.tzinfo is None or str(event.entity_global_id) != warehouse_global_id or not name or not code or
            len(name) > 200 or len(code) > 20 or not isinstance(payload["is_active"], bool) or
            not isinstance(payload["is_default"], bool)):
        raise ValueError("Warehouse configuration values are invalid")
    return {"warehouse_global_id": warehouse_global_id, "name": name, "code": code,
            "is_active": payload["is_active"], "is_default": payload["is_default"],
            "updated_at_utc": revision.astimezone(timezone.utc)}


def _item_type_config_payload(event):
    if str(event.entity_type) != "ITEM_TYPE":
        raise ValueError("Item Type configuration entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != ITEM_TYPE_CONFIG_FIELDS:
        raise ValueError("Item Type configuration payload does not match contract v1")
    try:
        item_type_global_id = str(UUID(str(payload["item_type_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Item Type configuration identity or revision is invalid")
    name = str(payload["name"] or "").strip(); description = str(payload["description"] or "").strip()
    if (revision.tzinfo is None or str(event.entity_global_id) != item_type_global_id or not name or
            len(name) > 250 or len(description) > 10000 or not isinstance(payload["is_active"], bool)):
        raise ValueError("Item Type configuration values are invalid")
    return {"item_type_global_id": item_type_global_id, "name": name, "description": description,
            "is_active": payload["is_active"], "updated_at_utc": revision.astimezone(timezone.utc)}


def _product_item_type_relation_payload(event):
    if str(event.entity_type) != "PRODUCT_ITEM_TYPE_RELATION":
        raise ValueError("Product Item Type relationship entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != PRODUCT_ITEM_TYPE_RELATION_FIELDS:
        raise ValueError("Product Item Type relationship payload does not match contract v1")
    try:
        product_global_id = str(UUID(str(payload["product_global_id"])))
        item_type_global_id = str(UUID(str(payload["item_type_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Product Item Type relationship identity or revision is invalid")
    if revision.tzinfo is None or str(event.entity_global_id) != product_global_id:
        raise ValueError("Product Item Type relationship entity identity is invalid")
    return {"product_global_id": product_global_id, "item_type_global_id": item_type_global_id,
            "updated_at_utc": revision.astimezone(timezone.utc)}


def _vendor_profile_payload(event):
    if str(event.entity_type) != "RESTAURANT_VENDOR_PROFILE":
        raise ValueError("Vendor profile entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != VENDOR_PROFILE_FIELDS:
        raise ValueError("Vendor profile payload does not match contract v1")
    try:
        vendor_global_id = str(UUID(str(payload["vendor_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Vendor profile identity or revision is invalid")
    name = str(payload["name"] or "").strip()
    contact = str(payload["contact"] or "").strip()
    address = str(payload["address"] or "").strip()
    if (revision.tzinfo is None or str(event.entity_global_id) != vendor_global_id or not name or
            len(name) > 200 or len(contact) > 100 or len(address) > 10000 or
            not isinstance(payload["is_active"], bool)):
        raise ValueError("Vendor profile values are invalid")
    return {"vendor_global_id": vendor_global_id, "name": name, "contact": contact,
            "address": address, "is_active": payload["is_active"],
            "updated_at_utc": revision.astimezone(timezone.utc)}


def _table_config_payload(event):
    if str(event.entity_type) != "RESTAURANT_TABLE":
        raise ValueError("Table configuration entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != TABLE_CONFIG_FIELDS:
        raise ValueError("Table configuration payload does not match contract v1")
    try:
        table_global_id = str(UUID(str(payload["table_global_id"])))
        floor_global_id = str(UUID(str(payload["floor_global_id"])))
        revision = datetime.fromisoformat(str(payload["updated_at_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Table configuration identity or revision is invalid")
    if revision.tzinfo is None:
        raise ValueError("Table configuration revision must be UTC-aware")
    revision = revision.astimezone(timezone.utc)
    if str(event.entity_global_id) != table_global_id:
        raise ValueError("Table configuration entity identity is invalid")
    table_code = str(payload["table_code"] or "").strip()
    name = str(payload["name"] or "").strip()
    if not table_code or len(table_code) > 100 or not name or len(name) > 200:
        raise ValueError("Table configuration name is invalid")
    if isinstance(payload["seats"], bool) or isinstance(payload["sort_order"], bool):
        raise ValueError("Table configuration numeric values are invalid")
    try:
        seats = int(payload["seats"]); sort_order = int(payload["sort_order"])
    except (TypeError, ValueError):
        raise ValueError("Table configuration numeric values are invalid")
    if seats < 1 or seats > 10000 or sort_order < -1000000 or sort_order > 1000000:
        raise ValueError("Table configuration numeric values are out of range")
    if not isinstance(payload["is_active"], bool):
        raise ValueError("Table configuration active state is invalid")
    return {"table_global_id": table_global_id, "floor_global_id": floor_global_id,
            "table_code": table_code, "name": name, "seats": seats,
            "sort_order": sort_order, "is_active": payload["is_active"],
            "updated_at_utc": revision}


def _same_table_config(row, payload):
    return all(getattr(row, key) == payload[key] for key in (
        "floor_global_id", "table_code", "name", "seats", "sort_order", "is_active",
    ))


def _utc_revision(value):
    """SQLite test storage can return a naive datetime for a timezone column."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _table_config_conflict(session, event, device, row, payload, reason):
    session.add(RestaurantTableConfigConflict(
        company_id=device.company_id, branch_id=device.branch_id,
        table_global_id=payload["table_global_id"], event_id=str(event.event_id),
        received_revision_updated_at_utc=payload["updated_at_utc"],
        current_revision_updated_at_utc=_utc_revision(row.revision_updated_at_utc),
        reason=reason, payload=dict(event.payload),
    ))
    return {"conflict": True, "reason": reason}


def _upsert_restaurant_table_config(session, event, event_row, device):
    payload = _table_config_payload(event)
    row = session.scalar(select(RestaurantTableConfigProjection).where(
        RestaurantTableConfigProjection.company_id == device.company_id,
        RestaurantTableConfigProjection.table_global_id == payload["table_global_id"],
    ))
    if row is None:
        projection = dict(payload)
        revision = projection.pop("updated_at_utc")
        session.add(RestaurantTableConfigProjection(
            company_id=device.company_id, branch_id=device.branch_id,
            revision_event_id=event_row.event_id, revision_updated_at_utc=revision,
            updated_at_utc=now_utc(), **projection,
        ))
        return None
    if row.branch_id != device.branch_id:
        return _table_config_conflict(session, event, device, row, payload, "BRANCH_SCOPE_CONFLICT")
    current_revision = _utc_revision(row.revision_updated_at_utc)
    if payload["updated_at_utc"] < current_revision:
        return _table_config_conflict(session, event, device, row, payload, "STALE_REVISION")
    if payload["updated_at_utc"] == current_revision:
        if _same_table_config(row, payload):
            return None
        return _table_config_conflict(session, event, device, row, payload, "EQUAL_REVISION_CONFLICT")
    for key, value in payload.items():
        if key == "updated_at_utc":
            continue
        setattr(row, key, value)
    row.revision_updated_at_utc = payload["updated_at_utc"]
    row.revision_event_id = event_row.event_id
    row.updated_at_utc = now_utc()
    return None


def _upsert_restaurant_floor_config(session, event, event_row, device):
    payload = _floor_config_payload(event)
    row = session.scalar(select(RestaurantFloorConfigProjection).where(RestaurantFloorConfigProjection.company_id == device.company_id, RestaurantFloorConfigProjection.floor_global_id == payload["floor_global_id"]))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc")
        session.add(RestaurantFloorConfigProjection(company_id=device.company_id, branch_id=device.branch_id, revision_updated_at_utc=revision, revision_event_id=event_row.event_id, updated_at_utc=now_utc(), **values)); return None
    current = _utc_revision(row.revision_updated_at_utc)
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not all(getattr(row,k) == payload[k] for k in ("name","sort_order","is_active"))):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else ("STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT")
        session.add(RestaurantFloorConfigConflict(company_id=device.company_id,branch_id=device.branch_id,floor_global_id=payload["floor_global_id"],event_id=str(event.event_id),received_revision_updated_at_utc=payload["updated_at_utc"],current_revision_updated_at_utc=current,reason=reason,payload=dict(event.payload)))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current: return None
    row.name=payload["name"];row.sort_order=payload["sort_order"];row.is_active=payload["is_active"];row.revision_updated_at_utc=payload["updated_at_utc"];row.revision_event_id=event_row.event_id;row.updated_at_utc=now_utc(); return None


def _upsert_restaurant_customer_profile(session, event, event_row, device):
    """Project only customer master data; financial/credit values never enter here."""
    payload = _customer_profile_payload(event)
    row = session.scalar(select(RestaurantCustomerProfileProjection).where(
        RestaurantCustomerProfileProjection.company_id == device.company_id,
        RestaurantCustomerProfileProjection.customer_global_id == payload["customer_global_id"],
    ))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc")
        session.add(RestaurantCustomerProfileProjection(
            company_id=device.company_id, branch_id=device.branch_id,
            revision_updated_at_utc=revision, revision_event_id=event_row.event_id,
            updated_at_utc=now_utc(), **values,
        ))
        return None
    current = _utc_revision(row.revision_updated_at_utc)
    same = all(getattr(row, key) == payload[key] for key in ("name", "contact", "email", "address", "is_active"))
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not same):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else (
            "STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT"
        )
        session.add(RestaurantCustomerProfileConflict(
            company_id=device.company_id, branch_id=device.branch_id,
            customer_global_id=payload["customer_global_id"], event_id=str(event.event_id),
            received_revision_updated_at_utc=payload["updated_at_utc"],
            current_revision_updated_at_utc=current, reason=reason, payload=dict(event.payload),
        ))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current:
        return None
    row.name = payload["name"]; row.contact = payload["contact"]; row.email = payload["email"]; row.address = payload["address"]
    row.is_active = payload["is_active"]; row.revision_updated_at_utc = payload["updated_at_utc"]
    row.revision_event_id = event_row.event_id; row.updated_at_utc = now_utc()
    return None


def _upsert_restaurant_product_profile(session, event, event_row, device):
    """Project product/menu configuration only; inventory is never queried or stored."""
    payload = _product_profile_payload(event)
    row = session.scalar(select(RestaurantProductProfileProjection).where(
        RestaurantProductProfileProjection.company_id == device.company_id,
        RestaurantProductProfileProjection.product_global_id == payload["product_global_id"],
    ))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc")
        session.add(RestaurantProductProfileProjection(
            company_id=device.company_id, branch_id=device.branch_id,
            revision_updated_at_utc=revision, revision_event_id=event_row.event_id,
            updated_at_utc=now_utc(), **values,
        ))
        return None
    current = _utc_revision(row.revision_updated_at_utc)
    fields = ("name", "sku", "barcode", "barcode_type", "category", "selling_price", "is_menu_item", "is_kitchen_item", "menu_display_name", "menu_sequence", "inventory_mode", "is_active")
    same = all(getattr(row, key) == payload[key] for key in fields)
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not same):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else ("STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT")
        session.add(RestaurantProductProfileConflict(company_id=device.company_id, branch_id=device.branch_id,
            product_global_id=payload["product_global_id"], event_id=str(event.event_id),
            received_revision_updated_at_utc=payload["updated_at_utc"], current_revision_updated_at_utc=current,
            reason=reason, payload=dict(event.payload)))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current:
        return None
    for key in fields:
        setattr(row, key, payload[key])
    row.revision_updated_at_utc = payload["updated_at_utc"]; row.revision_event_id = event_row.event_id
    row.updated_at_utc = now_utc()
    return None


def _upsert_restaurant_uom_config(session, event, event_row, device):
    """Project only a UOM definition; never create conversions or local changes."""
    payload = _uom_config_payload(event)
    row = session.scalar(select(RestaurantUomConfigProjection).where(
        RestaurantUomConfigProjection.company_id == device.company_id,
        RestaurantUomConfigProjection.uom_global_id == payload["uom_global_id"],
    ))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc")
        session.add(RestaurantUomConfigProjection(
            company_id=device.company_id, branch_id=device.branch_id,
            revision_updated_at_utc=revision, revision_event_id=event_row.event_id,
            updated_at_utc=now_utc(), **values,
        ))
        return None
    current = _utc_revision(row.revision_updated_at_utc)
    fields = ("name", "code", "dimension", "is_active")
    same = all(getattr(row, key) == payload[key] for key in fields)
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not same):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else (
            "STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT"
        )
        session.add(RestaurantUomConfigConflict(
            company_id=device.company_id, branch_id=device.branch_id,
            uom_global_id=payload["uom_global_id"], event_id=str(event.event_id),
            received_revision_updated_at_utc=payload["updated_at_utc"],
            current_revision_updated_at_utc=current, reason=reason, payload=dict(event.payload),
        ))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current:
        return None
    for key in fields:
        setattr(row, key, payload[key])
    row.revision_updated_at_utc = payload["updated_at_utc"]; row.revision_event_id = event_row.event_id
    row.updated_at_utc = now_utc()
    return None


def _upsert_restaurant_uom_conversion(session, event, event_row, device):
    """Project configuration metadata only; do not apply any conversion or stock mutation."""
    payload = _uom_conversion_payload(event)
    row = session.scalar(select(RestaurantUomConversionProjection).where(
        RestaurantUomConversionProjection.company_id == device.company_id,
        RestaurantUomConversionProjection.conversion_global_id == payload["conversion_global_id"],
    ))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc")
        session.add(RestaurantUomConversionProjection(
            company_id=device.company_id, branch_id=device.branch_id,
            revision_updated_at_utc=revision, revision_event_id=event_row.event_id,
            updated_at_utc=now_utc(), **values,
        ))
        return None
    current = _utc_revision(row.revision_updated_at_utc)
    fields = ("from_uom_global_id", "to_uom_global_id", "factor", "product_global_id", "is_active")
    same = all(getattr(row, key) == payload[key] for key in fields)
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not same):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else (
            "STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT"
        )
        session.add(RestaurantUomConversionConflict(
            company_id=device.company_id, branch_id=device.branch_id,
            conversion_global_id=payload["conversion_global_id"], event_id=str(event.event_id),
            received_revision_updated_at_utc=payload["updated_at_utc"],
            current_revision_updated_at_utc=current, reason=reason, payload=dict(event.payload),
        ))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current:
        return None
    for key in fields:
        setattr(row, key, payload[key])
    row.revision_updated_at_utc = payload["updated_at_utc"]; row.revision_event_id = event_row.event_id
    row.updated_at_utc = now_utc()
    return None


def _recipe_lines(session, projection_id):
    return [{"product_global_id": row.product_global_id, "quantity": row.quantity,
             "uom_global_id": row.uom_global_id, "sequence": row.sequence}
            for row in session.scalars(select(RestaurantRecipeConfigIngredientProjection).where(
                RestaurantRecipeConfigIngredientProjection.recipe_projection_id == projection_id
            ).order_by(RestaurantRecipeConfigIngredientProjection.sequence)).all()]


def _replace_recipe_lines(session, projection_id, ingredients):
    session.execute(delete(RestaurantRecipeConfigIngredientProjection).where(
        RestaurantRecipeConfigIngredientProjection.recipe_projection_id == projection_id
    ))
    for line in ingredients:
        session.add(RestaurantRecipeConfigIngredientProjection(recipe_projection_id=projection_id, **line))


def _upsert_restaurant_recipe_config(session, event, event_row, device):
    """Project the current aggregate BOM only; never create production or stock effects."""
    payload = _recipe_config_payload(event)
    row = session.scalar(select(RestaurantRecipeConfigProjection).where(
        RestaurantRecipeConfigProjection.company_id == device.company_id,
        RestaurantRecipeConfigProjection.recipe_global_id == payload["recipe_global_id"],
    ))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc"); ingredients = values.pop("ingredients")
        row = RestaurantRecipeConfigProjection(company_id=device.company_id, branch_id=device.branch_id,
            revision_updated_at_utc=revision, revision_event_id=event_row.event_id, updated_at_utc=now_utc(), **values)
        session.add(row); session.flush(); _replace_recipe_lines(session, row.id, ingredients)
        return None
    current = _utc_revision(row.revision_updated_at_utc)
    fields = ("name", "finished_product_global_id", "yield_quantity", "yield_uom_global_id", "mode", "is_active")
    same = (all(getattr(row, key) == payload[key] for key in fields) and
            _recipe_lines(session, row.id) == payload["ingredients"])
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not same):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else (
            "STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT"
        )
        session.add(RestaurantRecipeConfigConflict(company_id=device.company_id, branch_id=device.branch_id,
            recipe_global_id=payload["recipe_global_id"], event_id=str(event.event_id),
            received_revision_updated_at_utc=payload["updated_at_utc"], current_revision_updated_at_utc=current,
            reason=reason, payload=dict(event.payload)))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current:
        return None
    for key in fields:
        setattr(row, key, payload[key])
    _replace_recipe_lines(session, row.id, payload["ingredients"])
    row.revision_updated_at_utc = payload["updated_at_utc"]; row.revision_event_id = event_row.event_id
    row.updated_at_utc = now_utc()
    return None


def _upsert_restaurant_warehouse_config(session, event, event_row, device):
    """Project warehouse master metadata only; never infer or alter inventory."""
    payload = _warehouse_config_payload(event)
    row = session.scalar(select(RestaurantWarehouseConfigProjection).where(
        RestaurantWarehouseConfigProjection.company_id == device.company_id,
        RestaurantWarehouseConfigProjection.warehouse_global_id == payload["warehouse_global_id"],
    ))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc")
        session.add(RestaurantWarehouseConfigProjection(company_id=device.company_id, branch_id=device.branch_id,
            revision_updated_at_utc=revision, revision_event_id=event_row.event_id, updated_at_utc=now_utc(), **values))
        return None
    current = _utc_revision(row.revision_updated_at_utc)
    fields = ("name", "code", "is_active", "is_default")
    same = all(getattr(row, key) == payload[key] for key in fields)
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not same):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else (
            "STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT"
        )
        session.add(RestaurantWarehouseConfigConflict(company_id=device.company_id, branch_id=device.branch_id,
            warehouse_global_id=payload["warehouse_global_id"], event_id=str(event.event_id),
            received_revision_updated_at_utc=payload["updated_at_utc"], current_revision_updated_at_utc=current,
            reason=reason, payload=dict(event.payload)))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current:
        return None
    for key in fields:
        setattr(row, key, payload[key])
    row.revision_updated_at_utc = payload["updated_at_utc"]; row.revision_event_id = event_row.event_id
    row.updated_at_utc = now_utc()
    return None


def _upsert_restaurant_item_type_config(session, event, event_row, device):
    """Project Item Type metadata only; never alter products, recipes, or stock."""
    payload = _item_type_config_payload(event)
    row = session.scalar(select(RestaurantItemTypeConfigProjection).where(
        RestaurantItemTypeConfigProjection.company_id == device.company_id,
        RestaurantItemTypeConfigProjection.item_type_global_id == payload["item_type_global_id"],
    ))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc")
        session.add(RestaurantItemTypeConfigProjection(company_id=device.company_id, branch_id=device.branch_id,
            revision_updated_at_utc=revision, revision_event_id=event_row.event_id, updated_at_utc=now_utc(), **values))
        return None
    current = _utc_revision(row.revision_updated_at_utc)
    fields = ("name", "description", "is_active")
    same = all(getattr(row, key) == payload[key] for key in fields)
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not same):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else (
            "STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT"
        )
        session.add(RestaurantItemTypeConfigConflict(company_id=device.company_id, branch_id=device.branch_id,
            item_type_global_id=payload["item_type_global_id"], event_id=str(event.event_id),
            received_revision_updated_at_utc=payload["updated_at_utc"], current_revision_updated_at_utc=current,
            reason=reason, payload=dict(event.payload)))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current:
        return None
    for key in fields:
        setattr(row, key, payload[key])
    row.revision_updated_at_utc = payload["updated_at_utc"]; row.revision_event_id = event_row.event_id
    row.updated_at_utc = now_utc()
    return None


def _upsert_restaurant_product_item_type_relation(session, event, event_row, device):
    """Project one existing Product-to-Item-Type link; never change either master."""
    payload = _product_item_type_relation_payload(event)
    product = session.scalar(select(RestaurantProductProfileProjection).where(
        RestaurantProductProfileProjection.company_id == device.company_id,
        RestaurantProductProfileProjection.product_global_id == payload["product_global_id"],
    ))
    item_type = session.scalar(select(RestaurantItemTypeConfigProjection).where(
        RestaurantItemTypeConfigProjection.company_id == device.company_id,
        RestaurantItemTypeConfigProjection.item_type_global_id == payload["item_type_global_id"],
    ))
    if product is None or product.branch_id != device.branch_id:
        raise ValueError("Product relationship reference is not recognized for this device branch")
    if item_type is None or item_type.branch_id != device.branch_id:
        raise ValueError("Item Type relationship reference is not recognized for this device branch")
    row = session.scalar(select(RestaurantProductItemTypeRelationProjection).where(
        RestaurantProductItemTypeRelationProjection.company_id == device.company_id,
        RestaurantProductItemTypeRelationProjection.product_global_id == payload["product_global_id"],
    ))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc")
        session.add(RestaurantProductItemTypeRelationProjection(company_id=device.company_id, branch_id=device.branch_id,
            revision_updated_at_utc=revision, revision_event_id=event_row.event_id, updated_at_utc=now_utc(), **values))
        return None
    current = _utc_revision(row.revision_updated_at_utc)
    same = row.item_type_global_id == payload["item_type_global_id"]
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not same):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else (
            "STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT"
        )
        session.add(RestaurantProductItemTypeRelationConflict(company_id=device.company_id, branch_id=device.branch_id,
            product_global_id=payload["product_global_id"], event_id=str(event.event_id),
            received_revision_updated_at_utc=payload["updated_at_utc"], current_revision_updated_at_utc=current,
            reason=reason, payload=dict(event.payload)))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current:
        return None
    row.item_type_global_id = payload["item_type_global_id"]
    row.revision_updated_at_utc = payload["updated_at_utc"]; row.revision_event_id = event_row.event_id
    row.updated_at_utc = now_utc()
    return None


def _upsert_restaurant_vendor_profile(session, event, event_row, device):
    """Project Vendor master metadata only; never touch purchase, payable, or stock data."""
    payload = _vendor_profile_payload(event)
    row = session.scalar(select(RestaurantVendorProfileProjection).where(
        RestaurantVendorProfileProjection.company_id == device.company_id,
        RestaurantVendorProfileProjection.vendor_global_id == payload["vendor_global_id"],
    ))
    if row is None:
        values = dict(payload); revision = values.pop("updated_at_utc")
        session.add(RestaurantVendorProfileProjection(company_id=device.company_id, branch_id=device.branch_id,
            revision_updated_at_utc=revision, revision_event_id=event_row.event_id, updated_at_utc=now_utc(), **values))
        return None
    current = _utc_revision(row.revision_updated_at_utc)
    fields = ("name", "contact", "address", "is_active")
    same = all(getattr(row, key) == payload[key] for key in fields)
    if row.branch_id != device.branch_id or payload["updated_at_utc"] < current or (payload["updated_at_utc"] == current and not same):
        reason = "BRANCH_SCOPE_CONFLICT" if row.branch_id != device.branch_id else (
            "STALE_REVISION" if payload["updated_at_utc"] < current else "EQUAL_REVISION_CONFLICT"
        )
        session.add(RestaurantVendorProfileConflict(company_id=device.company_id, branch_id=device.branch_id,
            vendor_global_id=payload["vendor_global_id"], event_id=str(event.event_id),
            received_revision_updated_at_utc=payload["updated_at_utc"], current_revision_updated_at_utc=current,
            reason=reason, payload=dict(event.payload)))
        return {"conflict": True, "reason": reason}
    if payload["updated_at_utc"] == current:
        return None
    for key in fields:
        setattr(row, key, payload[key])
    row.revision_updated_at_utc = payload["updated_at_utc"]; row.revision_event_id = event_row.event_id
    row.updated_at_utc = now_utc()
    return None


def _number(payload, *names):
    for name in names:
        if name in payload:
            try: return Decimal(str(payload[name] or 0))
            except Exception: return Decimal("0")
    return Decimal("0")


def _quick_sale_uuid(value, label):
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(label + " is invalid") from exc


def _quick_sale_decimal(value, label, money=False, positive=False, negative=False):
    if isinstance(value, bool) or not isinstance(value, str):
        raise ValueError(label + " must be a decimal string")
    try:
        amount = Decimal(value)
    except (TypeError, ValueError, ArithmeticError):
        raise ValueError(label + " is invalid") from None
    if (not amount.is_finite() or abs(amount) > Decimal("9999999999999999.999999") or
            (money and amount != amount.quantize(Decimal("0.01"))) or
            (positive and amount <= 0) or (negative and amount >= 0)):
        raise ValueError(label + " is invalid")
    return amount


def _quick_sale_timestamp(value, label):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        raise ValueError(label + " is invalid") from None
    if parsed.tzinfo is None:
        raise ValueError(label + " must include UTC offset")
    return parsed.astimezone(timezone.utc)


def _quick_sale_completed_payload(event):
    """Validate the immutable completed Sale fact without consulting mutable recipes."""
    if str(event.entity_type) != "RESTAURANT_QUICK_SALE":
        raise ValueError("Quick Sale entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != QUICK_SALE_COMPLETED_FIELDS:
        raise ValueError("Quick Sale payload does not match contract v1")
    sale_global_id = _quick_sale_uuid(payload["sale_global_id"], "Sale global identity")
    if str(event.entity_global_id) != sale_global_id:
        raise ValueError("Quick Sale entity identity is invalid")
    invoice_number = str(payload["invoice_number"] or "").strip()
    source = str(payload["source"] or "").strip().upper()
    payment_method = str(payload["payment_method"] or "").strip().upper()
    discount_type = str(payload["discount_type"] or "").strip().upper()
    if (not invoice_number or len(invoice_number) > 100 or source != "QUICK_SALE" or
            payment_method not in ("CASH", "CARD", "CREDIT", "ONLINE", "CHEQUE", "LOAN") or
            discount_type not in ("NONE", "FIXED", "PERCENT")):
        raise ValueError("Quick Sale values are invalid")
    customer_global_id = payload["customer_global_id"]
    if customer_global_id is not None:
        customer_global_id = _quick_sale_uuid(customer_global_id, "Quick Sale customer global identity")
    if payment_method == "CREDIT" and customer_global_id is None:
        raise ValueError("Credit Quick Sale requires a customer")
    subtotal = _quick_sale_decimal(payload["subtotal"], "Quick Sale subtotal", money=True)
    discount_value = _quick_sale_decimal(payload["discount_value"], "Quick Sale discount value", money=True)
    discount_amount = _quick_sale_decimal(payload["discount_amount"], "Quick Sale discount amount", money=True)
    net_total = _quick_sale_decimal(payload["net_total"], "Quick Sale net total", money=True)
    if subtotal < 0 or discount_value < 0 or discount_amount < 0 or net_total < 0 or subtotal - discount_amount != net_total:
        raise ValueError("Quick Sale totals are invalid")
    completed_at_utc = _quick_sale_timestamp(payload["completed_at_utc"], "Quick Sale completed timestamp")
    if not isinstance(payload["lines"], list) or not payload["lines"]:
        raise ValueError("Quick Sale lines are invalid")
    lines, lines_by_id = [], {}
    line_subtotal = line_discount = line_net = Decimal("0")
    for line in payload["lines"]:
        if not isinstance(line, dict) or set(line) != QUICK_SALE_LINE_FIELDS:
            raise ValueError("Quick Sale line payload does not match contract v1")
        line_gid = _quick_sale_uuid(line["sale_line_global_id"], "Quick Sale line global identity")
        if line_gid in lines_by_id:
            raise ValueError("Quick Sale line identity is duplicated")
        product_gid = _quick_sale_uuid(line["product_global_id"], "Quick Sale product global identity")
        warehouse_gid = _quick_sale_uuid(line["warehouse_global_id"], "Quick Sale warehouse global identity")
        quantity = _quick_sale_decimal(line["quantity"], "Quick Sale line quantity", positive=True)
        unit_price = _quick_sale_decimal(line["unit_price"], "Quick Sale line price", money=True)
        unit_cost = _quick_sale_decimal(line["unit_cost"], "Quick Sale line cost", money=True)
        line_discount_amount = _quick_sale_decimal(line["line_discount"], "Quick Sale line discount", money=True)
        net_amount = _quick_sale_decimal(line["net_amount"], "Quick Sale line amount", money=True)
        mode = str(line["inventory_mode_at_sale"] or "").strip().upper()
        if mode not in ("STANDARD", "BATCH", "MADE_TO_ORDER") or unit_price < 0 or unit_cost < 0 or line_discount_amount < 0 or net_amount < 0:
            raise ValueError("Quick Sale line values are invalid")
        gross = (quantity * unit_price).quantize(Decimal("0.01"))
        if gross - line_discount_amount != net_amount:
            raise ValueError("Quick Sale line totals are invalid")
        parsed = {"sale_line_global_id": line_gid, "product_global_id": product_gid,
                  "warehouse_global_id": warehouse_gid, "quantity": quantity, "unit_price": unit_price,
                  "unit_cost": unit_cost, "line_discount": line_discount_amount, "net_amount": net_amount,
                  "inventory_mode_at_sale": mode}
        lines.append(parsed); lines_by_id[line_gid] = parsed
        line_subtotal += gross; line_discount += line_discount_amount; line_net += net_amount
    if line_subtotal != subtotal or line_discount != discount_amount or line_net != net_total:
        raise ValueError("Quick Sale aggregate totals do not match lines")
    if not isinstance(payload["inventory_effects"], list) or not payload["inventory_effects"]:
        raise ValueError("Quick Sale inventory effects are invalid")
    effects, effect_keys, effects_by_line = [], set(), {}
    for effect in payload["inventory_effects"]:
        if not isinstance(effect, dict) or set(effect) != QUICK_SALE_EFFECT_FIELDS:
            raise ValueError("Quick Sale inventory effect payload does not match contract v1")
        effect_key = str(effect["effect_key"] or "").strip()
        if not effect_key or len(effect_key) > 160 or effect_key in effect_keys:
            raise ValueError("Quick Sale inventory effect key is invalid")
        source_line_gid = _quick_sale_uuid(effect["source_sale_line_global_id"], "Quick Sale effect line identity")
        if source_line_gid not in lines_by_id:
            raise ValueError("Quick Sale inventory effect references an unknown line")
        warehouse_gid = _quick_sale_uuid(effect["warehouse_global_id"], "Quick Sale effect warehouse identity")
        product_gid = _quick_sale_uuid(effect["product_global_id"], "Quick Sale effect product identity")
        quantity_delta = _quick_sale_decimal(effect["quantity_delta"], "Quick Sale effect quantity", negative=True)
        kind = str(effect["effect_kind"] or "").strip().upper()
        recipe_gid, version_number = effect["recipe_global_id"], effect["recipe_version_number"]
        source_line = lines_by_id[source_line_gid]
        if kind == "SALE_STOCK":
            if (source_line["inventory_mode_at_sale"] not in ("STANDARD", "BATCH") or recipe_gid is not None or
                    version_number is not None or product_gid != source_line["product_global_id"] or
                    warehouse_gid != source_line["warehouse_global_id"] or quantity_delta != -source_line["quantity"]):
                raise ValueError("Quick Sale stock effect does not match its line")
        elif kind == "MTO_INGREDIENT_CONSUMPTION":
            if source_line["inventory_mode_at_sale"] != "MADE_TO_ORDER":
                raise ValueError("Quick Sale MTO effect does not match its line")
            recipe_gid = _quick_sale_uuid(recipe_gid, "Quick Sale Recipe global identity")
            if isinstance(version_number, bool):
                raise ValueError("Quick Sale Recipe version is invalid")
            try:
                version_number = int(version_number)
            except (TypeError, ValueError):
                raise ValueError("Quick Sale Recipe version is invalid") from None
            if version_number <= 0:
                raise ValueError("Quick Sale Recipe version is invalid")
        else:
            raise ValueError("Quick Sale inventory effect kind is invalid")
        parsed = {"effect_key": effect_key, "source_sale_line_global_id": source_line_gid,
                  "warehouse_global_id": warehouse_gid, "product_global_id": product_gid,
                  "quantity_delta": quantity_delta, "effect_kind": kind, "recipe_global_id": recipe_gid,
                  "recipe_version_number": version_number}
        effects.append(parsed); effect_keys.add(effect_key); effects_by_line.setdefault(source_line_gid, []).append(parsed)
    for line in lines:
        item_effects = effects_by_line.get(line["sale_line_global_id"], [])
        if line["inventory_mode_at_sale"] in ("STANDARD", "BATCH") and len(item_effects) != 1:
            raise ValueError("Quick Sale stock line must have exactly one inventory effect")
        if line["inventory_mode_at_sale"] == "MADE_TO_ORDER" and not item_effects:
            raise ValueError("Quick Sale MTO line must have ingredient consumption effects")
    return {"sale_global_id": sale_global_id, "invoice_number": invoice_number, "customer_global_id": customer_global_id,
            "payment_method": payment_method, "subtotal": subtotal, "discount_type": discount_type,
            "discount_value": discount_value, "discount_amount": discount_amount, "net_total": net_total,
            "completed_at_utc": completed_at_utc, "lines": lines, "effects": effects}


def _quick_sale_reference(session, model, field, global_id, device, label):
    row = session.scalar(select(model).where(field == global_id))
    if row is None:
        raise RetryableDependencyError(label + " profile has not arrived")
    if row.company_id != device.company_id or row.branch_id != device.branch_id:
        raise ValueError(label + " reference is outside the authenticated tenant branch")


def _upsert_restaurant_quick_sale_completed(session, event, event_row, device):
    """Project an accepted immutable local Sale; never call Cloud stock/accounting services."""
    payload = _quick_sale_completed_payload(event)
    if payload["customer_global_id"] is not None:
        _quick_sale_reference(session, RestaurantCustomerProfileProjection,
                              RestaurantCustomerProfileProjection.customer_global_id,
                              payload["customer_global_id"], device, "Customer")
    for line in payload["lines"]:
        _quick_sale_reference(session, RestaurantProductProfileProjection,
                              RestaurantProductProfileProjection.product_global_id,
                              line["product_global_id"], device, "Product")
        _quick_sale_reference(session, RestaurantWarehouseConfigProjection,
                              RestaurantWarehouseConfigProjection.warehouse_global_id,
                              line["warehouse_global_id"], device, "Warehouse")
    for effect in payload["effects"]:
        _quick_sale_reference(session, RestaurantProductProfileProjection,
                              RestaurantProductProfileProjection.product_global_id,
                              effect["product_global_id"], device, "Inventory-effect Product")
        _quick_sale_reference(session, RestaurantWarehouseConfigProjection,
                              RestaurantWarehouseConfigProjection.warehouse_global_id,
                              effect["warehouse_global_id"], device, "Inventory-effect Warehouse")
    existing = session.scalar(select(RestaurantQuickSaleProjection).where(
        RestaurantQuickSaleProjection.company_id == device.company_id,
        RestaurantQuickSaleProjection.sale_global_id == payload["sale_global_id"],
    ))
    raw_payload = dict(event.payload)
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != raw_payload:
            raise ValueError("Quick Sale immutable identity conflicts")
        return None
    sale = RestaurantQuickSaleProjection(company_id=device.company_id, branch_id=device.branch_id,
        created_event_id=str(event.event_id), payload=raw_payload,
        **{key: payload[key] for key in ("sale_global_id", "invoice_number", "customer_global_id", "payment_method",
                                         "subtotal", "discount_type", "discount_value", "discount_amount", "net_total",
                                         "completed_at_utc")})
    session.add(sale)
    for line in payload["lines"]:
        session.add(RestaurantQuickSaleLineProjection(company_id=device.company_id, branch_id=device.branch_id,
            sale_global_id=payload["sale_global_id"], **line))
    for effect in payload["effects"]:
        effect_payload = {
            key: (str(value) if isinstance(value, Decimal) else value)
            for key, value in effect.items()
        }
        session.add(RestaurantQuickSaleInventoryEffectProjection(company_id=device.company_id, branch_id=device.branch_id,
            event_id=str(event.event_id), sale_global_id=payload["sale_global_id"], occurred_at_utc=payload["completed_at_utc"],
            payload=effect_payload, **{key: effect[key] for key in ("effect_key", "source_sale_line_global_id", "warehouse_global_id",
                                                                    "product_global_id", "quantity_delta", "effect_kind",
                                                                    "recipe_global_id", "recipe_version_number")}))
    return None


def _dine_in_placement_payload(event):
    """Validate a placement as immutable evidence, never as a stock command."""
    if str(event.entity_type) != "RESTAURANT_DINE_IN_PLACEMENT":
        raise ValueError("Dine-In placement entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != DINE_IN_PLACEMENT_FIELDS:
        raise ValueError("Dine-In placement payload does not match contract v1")
    placement_gid = _quick_sale_uuid(payload["placement_global_id"], "Dine-In placement identity")
    order_gid = _quick_sale_uuid(payload["order_global_id"], "Dine-In order identity")
    floor_gid = _quick_sale_uuid(payload["floor_global_id"], "Dine-In floor identity")
    table_gid = _quick_sale_uuid(payload["table_global_id"], "Dine-In table identity")
    warehouse_gid = _quick_sale_uuid(payload["warehouse_global_id"], "Dine-In warehouse identity")
    committed_at = _quick_sale_timestamp(payload["committed_at_utc"], "Dine-In placement timestamp")
    if str(event.entity_global_id) != placement_gid or isinstance(payload["revision"], bool):
        raise ValueError("Dine-In placement identity is invalid")
    try:
        revision = int(payload["revision"])
    except (TypeError, ValueError):
        raise ValueError("Dine-In placement revision is invalid") from None
    if revision <= 0 or revision > 1000000000 or not isinstance(payload["placed_lines"], list) or not payload["placed_lines"]:
        raise ValueError("Dine-In placement lines are invalid")
    lines, by_line = [], {}
    for line in payload["placed_lines"]:
        if not isinstance(line, dict) or set(line) != DINE_IN_PLACED_LINE_FIELDS:
            raise ValueError("Dine-In placed line payload does not match contract v1")
        line_gid = _quick_sale_uuid(line["order_line_global_id"], "Dine-In order line identity")
        product_gid = _quick_sale_uuid(line["product_global_id"], "Dine-In placed product identity")
        quantity = _quick_sale_decimal(line["quantity_placed"], "Dine-In placed quantity", positive=True)
        mode = str(line["inventory_mode_at_placement"] or "").upper()
        if line_gid in by_line or mode not in ("STANDARD", "BATCH", "MADE_TO_ORDER"):
            raise ValueError("Dine-In placed line values are invalid")
        parsed = {"order_line_global_id": line_gid, "product_global_id": product_gid,
                  "quantity_placed": quantity, "inventory_mode_at_placement": mode}
        lines.append(parsed); by_line[line_gid] = parsed
    if not isinstance(payload["inventory_effects"], list) or not payload["inventory_effects"]:
        raise ValueError("Dine-In placement inventory effects are invalid")
    effects, by_line_effects, keys = [], {}, set()
    for effect in payload["inventory_effects"]:
        if not isinstance(effect, dict) or set(effect) != DINE_IN_PLACEMENT_EFFECT_FIELDS:
            raise ValueError("Dine-In placement inventory effect payload does not match contract v1")
        key = str(effect["effect_key"] or "").strip()
        source = _quick_sale_uuid(effect["source_order_line_global_id"], "Dine-In effect source line identity")
        product = _quick_sale_uuid(effect["product_global_id"], "Dine-In effect product identity")
        warehouse = _quick_sale_uuid(effect["warehouse_global_id"], "Dine-In effect warehouse identity")
        quantity = _quick_sale_decimal(effect["quantity_delta"], "Dine-In effect quantity", negative=True)
        kind = str(effect["effect_kind"] or "").upper()
        mode = str(effect["inventory_mode_at_placement"] or "").upper()
        if not key or len(key) > 160 or key in keys or source not in by_line or mode != by_line[source]["inventory_mode_at_placement"]:
            raise ValueError("Dine-In placement inventory effect is invalid")
        recipe_gid = effect["recipe_global_id"]; version_gid = effect["recipe_version_global_id"]
        source_line = by_line[source]
        if mode == "STANDARD":
            if kind != "DINE_IN_STANDARD_DEDUCTION" or product != source_line["product_global_id"] or warehouse != warehouse_gid or quantity != -source_line["quantity_placed"] or recipe_gid is not None or version_gid is not None:
                raise ValueError("Dine-In Standard effect does not match its placement line")
        elif mode == "BATCH":
            if kind != "DINE_IN_BATCH_DEDUCTION" or product != source_line["product_global_id"] or warehouse != warehouse_gid or quantity != -source_line["quantity_placed"] or recipe_gid is not None or version_gid is not None:
                raise ValueError("Dine-In Batch effect does not match its placement line")
        elif mode == "MADE_TO_ORDER":
            if kind != "DINE_IN_MTO_INGREDIENT_CONSUMPTION" or warehouse != warehouse_gid:
                raise ValueError("Dine-In MTO effect does not match its placement line")
            recipe_gid = _quick_sale_uuid(recipe_gid, "Dine-In MTO recipe identity")
            version_gid = _quick_sale_uuid(version_gid, "Dine-In MTO recipe version identity")
        else:
            raise ValueError("Dine-In placement inventory mode is invalid")
        parsed = {"effect_key": key, "source_order_line_global_id": source, "warehouse_global_id": warehouse,
                  "product_global_id": product, "quantity_delta": quantity, "effect_kind": kind,
                  "inventory_mode_at_placement": mode, "recipe_global_id": recipe_gid,
                  "recipe_version_global_id": version_gid}
        effects.append(parsed); keys.add(key); by_line_effects.setdefault(source, []).append(parsed)
    for line in lines:
        line_effects = by_line_effects.get(line["order_line_global_id"], [])
        if line["inventory_mode_at_placement"] in ("STANDARD", "BATCH") and len(line_effects) != 1:
            raise ValueError("Dine-In stock placement line must have exactly one inventory effect")
        if line["inventory_mode_at_placement"] == "MADE_TO_ORDER" and not line_effects:
            raise ValueError("Dine-In MTO placement line requires ingredient effects")
    return {"placement_global_id": placement_gid, "order_global_id": order_gid, "floor_global_id": floor_gid,
            "table_global_id": table_gid, "warehouse_global_id": warehouse_gid, "revision": revision,
            "committed_at_utc": committed_at, "lines": lines, "effects": effects}


def _upsert_restaurant_dine_in_placement(session, event, _event_row, device):
    """Project one immutable local placement without invoking inventory/accounting logic."""
    payload = _dine_in_placement_payload(event)
    _quick_sale_reference(session, RestaurantFloorConfigProjection,
                          RestaurantFloorConfigProjection.floor_global_id, payload["floor_global_id"], device, "Floor")
    table = session.scalar(select(RestaurantTableConfigProjection).where(RestaurantTableConfigProjection.table_global_id == payload["table_global_id"]))
    if table is None:
        raise RetryableDependencyError("Table profile has not arrived")
    if table.company_id != device.company_id or table.branch_id != device.branch_id or table.floor_global_id != payload["floor_global_id"]:
        raise ValueError("Table reference is outside the authenticated tenant branch")
    _quick_sale_reference(session, RestaurantWarehouseConfigProjection, RestaurantWarehouseConfigProjection.warehouse_global_id, payload["warehouse_global_id"], device, "Warehouse")
    for line in payload["lines"]:
        _quick_sale_reference(session, RestaurantProductProfileProjection, RestaurantProductProfileProjection.product_global_id, line["product_global_id"], device, "Placed-line Product")
    for effect in payload["effects"]:
        _quick_sale_reference(session, RestaurantProductProfileProjection, RestaurantProductProfileProjection.product_global_id, effect["product_global_id"], device, "Inventory-effect Product")
        _quick_sale_reference(session, RestaurantWarehouseConfigProjection, RestaurantWarehouseConfigProjection.warehouse_global_id, effect["warehouse_global_id"], device, "Inventory-effect Warehouse")
        if effect["recipe_global_id"] is not None:
            _quick_sale_reference(session, RestaurantRecipeConfigProjection, RestaurantRecipeConfigProjection.recipe_global_id, effect["recipe_global_id"], device, "MTO Recipe")
    raw_payload = dict(event.payload)
    existing_order = session.scalar(select(RestaurantDineInOrderProjection).where(RestaurantDineInOrderProjection.company_id == device.company_id, RestaurantDineInOrderProjection.order_global_id == payload["order_global_id"]))
    if existing_order is None:
        session.add(RestaurantDineInOrderProjection(company_id=device.company_id, branch_id=device.branch_id, order_global_id=payload["order_global_id"], floor_global_id=payload["floor_global_id"], table_global_id=payload["table_global_id"], warehouse_global_id=payload["warehouse_global_id"], first_placement_at_utc=payload["committed_at_utc"], created_event_id=str(event.event_id)))
    elif (existing_order.branch_id != device.branch_id or existing_order.floor_global_id != payload["floor_global_id"] or existing_order.table_global_id != payload["table_global_id"] or existing_order.warehouse_global_id != payload["warehouse_global_id"]):
        raise ValueError("Dine-In order identity conflicts with table, floor, warehouse, or branch")
    existing = session.scalar(select(RestaurantDineInPlacementProjection).where(RestaurantDineInPlacementProjection.company_id == device.company_id, RestaurantDineInPlacementProjection.placement_global_id == payload["placement_global_id"]))
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != raw_payload:
            raise ValueError("Dine-In placement immutable identity conflicts")
        return None
    revision_owner = session.scalar(select(RestaurantDineInPlacementProjection).where(RestaurantDineInPlacementProjection.company_id == device.company_id, RestaurantDineInPlacementProjection.order_global_id == payload["order_global_id"], RestaurantDineInPlacementProjection.revision == payload["revision"]))
    if revision_owner is not None:
        raise ValueError("Dine-In order revision belongs to another placement")
    for effect in payload["effects"]:
        prior = session.scalar(select(RestaurantDineInPlacementInventoryEffectProjection).where(RestaurantDineInPlacementInventoryEffectProjection.company_id == device.company_id, RestaurantDineInPlacementInventoryEffectProjection.effect_key == effect["effect_key"]))
        if prior is not None:
            raise ValueError("Dine-In placement effect identity conflicts")
    session.add(RestaurantDineInPlacementProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id, created_event_id=str(event.event_id), payload=raw_payload, **{key: payload[key] for key in ("placement_global_id", "order_global_id", "floor_global_id", "table_global_id", "warehouse_global_id", "revision", "committed_at_utc")}))
    for line in payload["lines"]:
        line_payload = {key: (str(value) if isinstance(value, Decimal) else value) for key, value in line.items()}
        session.add(RestaurantDineInPlacementLineProjection(company_id=device.company_id, branch_id=device.branch_id, placement_global_id=payload["placement_global_id"], data=line_payload, **line))
    for effect in payload["effects"]:
        effect_payload = {key: (str(value) if isinstance(value, Decimal) else value) for key, value in effect.items()}
        session.add(RestaurantDineInPlacementInventoryEffectProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id, event_id=str(event.event_id), placement_global_id=payload["placement_global_id"], occurred_at_utc=payload["committed_at_utc"], payload=effect_payload, **effect))
    return None


def _dine_in_financial_payload(event, kind):
    fields = {"BILL": DINE_IN_BILL_FIELDS, "PAYMENT": DINE_IN_PAYMENT_FIELDS, "REVERSAL": DINE_IN_REVERSAL_FIELDS}[kind]
    if not isinstance(event.payload, dict) or set(event.payload) != fields:
        raise ValueError("Dine-In financial payload does not match contract v1")
    return event.payload


def _dine_in_drawer(payload, method, amount, session_field="pos_session_global_id"):
    drawer = payload["drawer_effect"]
    session_gid = payload.get(session_field) or (drawer.get("pos_session_global_id") if isinstance(drawer, dict) else None)
    if method == "CASH":
        if not isinstance(drawer, dict) or set(drawer) != {"effect_key", "direction", "amount", "pos_session_global_id"}:
            raise ValueError("Cash Dine-In financial fact requires drawer evidence")
        if not str(drawer["effect_key"] or "") or _quick_sale_uuid(drawer["pos_session_global_id"], "Drawer session") != _quick_sale_uuid(session_gid, "POS session") or _quick_sale_decimal(drawer["amount"], "Drawer amount", money=True, positive=True) != amount:
            raise ValueError("Cash Dine-In drawer evidence is invalid")
        return drawer
    if drawer is not None or session_gid is not None:
        raise ValueError("Only Cash Dine-In financial facts may include drawer/session evidence")
    return None


def _upsert_restaurant_dine_in_bill(session, event, _event_row, device):
    if str(event.entity_type) != "RESTAURANT_DINE_IN_BILL": raise ValueError("Dine-In bill entity type is invalid")
    p = _dine_in_financial_payload(event, "BILL")
    gid = _quick_sale_uuid(p["bill_global_id"], "Bill identity")
    if str(event.entity_global_id) != gid: raise ValueError("Dine-In bill entity identity is invalid")
    order_gid = _quick_sale_uuid(p["order_global_id"], "Dine-In order identity")
    issued = _quick_sale_timestamp(p["issued_at_utc"], "Bill timestamp")
    for key in ("subtotal", "discount_amount", "tax_amount", "total_amount"):
        _quick_sale_decimal(p[key], "Bill " + key, money=True)
    order = session.scalar(select(RestaurantDineInOrderProjection).where(RestaurantDineInOrderProjection.company_id == device.company_id, RestaurantDineInOrderProjection.order_global_id == order_gid))
    if order is None: raise RetryableDependencyError("Dine-In order placement has not arrived")
    if order.branch_id != device.branch_id or order.floor_global_id != _quick_sale_uuid(p["floor_global_id"], "Floor identity") or order.table_global_id != _quick_sale_uuid(p["table_global_id"], "Table identity"): raise ValueError("Dine-In bill order relationship conflicts")
    if p["customer_global_id"] is not None: _quick_sale_reference(session, RestaurantCustomerProfileProjection, RestaurantCustomerProfileProjection.customer_global_id, _quick_sale_uuid(p["customer_global_id"], "Customer identity"), device, "Customer")
    if not isinstance(p["lines"], list) or not p["lines"]: raise ValueError("Dine-In bill lines are invalid")
    lines=[]
    for line in p["lines"]:
        if not isinstance(line, dict) or set(line) != DINE_IN_BILL_LINE_FIELDS: raise ValueError("Dine-In bill line is invalid")
        parsed={k: _quick_sale_uuid(line[k], k) for k in ("bill_line_global_id", "source_order_line_global_id", "product_global_id")}
        if not str(line["item_name"] or "").strip(): raise ValueError("Dine-In bill item name is invalid")
        for key in ("quantity", "unit_price", "line_total"): _quick_sale_decimal(line[key], "Bill line " + key, money=(key != "quantity"), positive=True)
        _quick_sale_reference(session, RestaurantProductProfileProjection, RestaurantProductProfileProjection.product_global_id, parsed["product_global_id"], device, "Bill Product")
        lines.append(parsed)
    existing=session.scalar(select(RestaurantDineInBillProjection).where(RestaurantDineInBillProjection.company_id==device.company_id, RestaurantDineInBillProjection.bill_global_id==gid))
    if existing:
        if existing.branch_id != device.branch_id or existing.payload != p: raise ValueError("Dine-In bill immutable identity conflicts")
        return None
    session.add(RestaurantDineInBillProjection(company_id=device.company_id,branch_id=device.branch_id,device_id=device.id,bill_global_id=gid,order_global_id=order_gid,customer_global_id=p["customer_global_id"],bill_number=str(p["bill_number"]),issued_at_utc=issued,subtotal=_quick_sale_decimal(p["subtotal"],"Bill subtotal",money=True),discount_amount=_quick_sale_decimal(p["discount_amount"],"Bill discount",money=True),tax_amount=_quick_sale_decimal(p["tax_amount"],"Bill tax",money=True),total_amount=_quick_sale_decimal(p["total_amount"],"Bill total",money=True),created_event_id=str(event.event_id),payload=dict(p)))
    for line in p["lines"]: session.add(RestaurantDineInBillLineProjection(company_id=device.company_id,branch_id=device.branch_id,bill_global_id=gid,bill_line_global_id=line["bill_line_global_id"],product_global_id=line["product_global_id"],data=dict(line)))


def _upsert_restaurant_dine_in_payment(session, event, _event_row, device):
    if str(event.entity_type) != "RESTAURANT_DINE_IN_PAYMENT": raise ValueError("Dine-In payment entity type is invalid")
    p=_dine_in_financial_payload(event,"PAYMENT"); gid=_quick_sale_uuid(p["payment_global_id"],"Payment identity")
    if str(event.entity_global_id)!=gid: raise ValueError("Dine-In payment entity identity is invalid")
    bill=session.scalar(select(RestaurantDineInBillProjection).where(RestaurantDineInBillProjection.company_id==device.company_id,RestaurantDineInBillProjection.bill_global_id==_quick_sale_uuid(p["bill_global_id"],"Bill identity")))
    if bill is None: raise RetryableDependencyError("Dine-In bill has not arrived")
    if bill.branch_id!=device.branch_id or bill.order_global_id!=_quick_sale_uuid(p["order_global_id"],"Order identity"): raise ValueError("Dine-In payment bill relationship conflicts")
    method=str(p["payment_method"] or "").upper(); amount=_quick_sale_decimal(p["amount"],"Payment amount",money=True,positive=True)
    if method not in ("CASH","CARD","BANK","CUSTOMER_CREDIT"): raise ValueError("Dine-In payment method is invalid")
    _dine_in_drawer(p,method,amount)
    if method=="CUSTOMER_CREDIT":
        if p["customer_global_id"] is None: raise ValueError("Customer Credit requires customer identity")
        _quick_sale_reference(session,RestaurantCustomerProfileProjection,RestaurantCustomerProfileProjection.customer_global_id,_quick_sale_uuid(p["customer_global_id"],"Customer identity"),device,"Customer")
    existing=session.scalar(select(RestaurantDineInPaymentProjection).where(RestaurantDineInPaymentProjection.company_id==device.company_id,RestaurantDineInPaymentProjection.payment_global_id==gid))
    if existing:
        if existing.branch_id!=device.branch_id or existing.payload!=p: raise ValueError("Dine-In payment immutable identity conflicts")
        return None
    session.add(RestaurantDineInPaymentProjection(company_id=device.company_id,branch_id=device.branch_id,device_id=device.id,payment_global_id=gid,bill_global_id=p["bill_global_id"],order_global_id=p["order_global_id"],payment_method=method,amount=amount,paid_at_utc=_quick_sale_timestamp(p["paid_at_utc"],"Payment timestamp"),payload=dict(p)))


def _upsert_restaurant_dine_in_payment_reversal(session,event,_event_row,device):
    if str(event.entity_type)!="RESTAURANT_DINE_IN_PAYMENT_REVERSAL": raise ValueError("Dine-In reversal entity type is invalid")
    p=_dine_in_financial_payload(event,"REVERSAL"); gid=_quick_sale_uuid(p["payment_reversal_global_id"],"Reversal identity")
    if str(event.entity_global_id)!=gid: raise ValueError("Dine-In reversal entity identity is invalid")
    payment=session.scalar(select(RestaurantDineInPaymentProjection).where(RestaurantDineInPaymentProjection.company_id==device.company_id,RestaurantDineInPaymentProjection.payment_global_id==_quick_sale_uuid(p["payment_global_id"],"Payment identity")))
    if payment is None: raise RetryableDependencyError("Dine-In payment has not arrived")
    method=str(p["payment_method"] or "").upper(); amount=_quick_sale_decimal(p["amount"],"Reversal amount",money=True,positive=True)
    if payment.branch_id!=device.branch_id or payment.bill_global_id!=_quick_sale_uuid(p["bill_global_id"],"Bill identity") or payment.order_global_id!=_quick_sale_uuid(p["order_global_id"],"Order identity") or payment.payment_method!=method or payment.amount!=amount: raise ValueError("Dine-In reversal payment relationship conflicts")
    drawer=_dine_in_drawer(p,method,amount)
    if method=="CASH" and drawer["direction"]!="OUT": raise ValueError("Cash Dine-In reversal drawer direction is invalid")
    existing=session.scalar(select(RestaurantDineInPaymentReversalProjection).where(RestaurantDineInPaymentReversalProjection.company_id==device.company_id,RestaurantDineInPaymentReversalProjection.payment_reversal_global_id==gid))
    if existing:
        if existing.branch_id!=device.branch_id or existing.payload!=p: raise ValueError("Dine-In reversal immutable identity conflicts")
        return None
    session.add(RestaurantDineInPaymentReversalProjection(company_id=device.company_id,branch_id=device.branch_id,device_id=device.id,payment_reversal_global_id=gid,payment_global_id=p["payment_global_id"],bill_global_id=p["bill_global_id"],order_global_id=p["order_global_id"],payment_method=method,amount=amount,reversed_at_utc=_quick_sale_timestamp(p["reversed_at_utc"],"Reversal timestamp"),payload=dict(p)))


def _dine_in_cancellation_payload(event):
    if str(event.entity_type) != "RESTAURANT_DINE_IN_CANCELLATION":
        raise ValueError("Dine-In cancellation entity type is invalid")
    p = event.payload
    if not isinstance(p, dict) or set(p) != DINE_IN_CANCELLATION_FIELDS:
        raise ValueError("Dine-In cancellation payload does not match contract v1")
    parsed = {key: _quick_sale_uuid(p[key], key) for key in ("cancellation_global_id", "order_global_id", "source_order_line_global_id", "source_placement_global_id", "product_global_id")}
    if str(event.entity_global_id) != parsed["cancellation_global_id"]:
        raise ValueError("Dine-In cancellation entity identity is invalid")
    parsed["quantity"] = _quick_sale_decimal(p["quantity"], "Cancellation quantity", positive=True)
    parsed["inventory_mode_at_placement"] = str(p["inventory_mode_at_placement"] or "").upper()
    parsed["disposition"] = str(p["disposition"] or "").upper()
    parsed["reason"] = str(p["reason"] or "").strip()
    parsed["preparation_state_at_approval"] = str(p["preparation_state_at_approval"] or "").upper()
    parsed["approved_at_utc"] = _quick_sale_timestamp(p["approved_at_utc"], "Cancellation approval timestamp")
    if (parsed["inventory_mode_at_placement"] not in ("STANDARD", "BATCH", "MADE_TO_ORDER")
            or parsed["disposition"] not in ("RETURN_TO_STOCK", "WASTE")
            or parsed["preparation_state_at_approval"] not in ("PENDING", "PREPARING", "READY", "COMPLETED", "UNKNOWN")
            or len(parsed["reason"]) > 2000):
        raise ValueError("Dine-In cancellation values are invalid")
    effects = p["inventory_effects"]
    if not isinstance(effects, list) or (parsed["disposition"] == "WASTE" and effects) or (parsed["disposition"] == "RETURN_TO_STOCK" and len(effects) != 1):
        raise ValueError("Dine-In cancellation inventory effects are invalid")
    parsed_effects = []
    for effect in effects:
        if not isinstance(effect, dict) or set(effect) != DINE_IN_CANCELLATION_EFFECT_FIELDS:
            raise ValueError("Dine-In cancellation inventory effect does not match contract v1")
        item = {key: _quick_sale_uuid(effect[key], key) for key in ("source_placement_global_id", "source_order_line_global_id", "product_global_id", "warehouse_global_id")}
        item["effect_key"] = str(effect["effect_key"] or "").strip()
        item["effect_type"] = str(effect["effect_type"] or "").upper()
        item["inventory_mode"] = str(effect["inventory_mode"] or "").upper()
        item["quantity_delta"] = _quick_sale_decimal(effect["quantity_delta"], "Cancellation return quantity", positive=True)
        if (not item["effect_key"] or len(item["effect_key"]) > 160 or item["effect_type"] != "DINE_IN_CANCELLATION_RETURN"
                or item["inventory_mode"] not in ("STANDARD", "BATCH") or item["inventory_mode"] != parsed["inventory_mode_at_placement"]
                or item["quantity_delta"] != parsed["quantity"]
                or any(item[key] != parsed[key] for key in ("source_placement_global_id", "source_order_line_global_id", "product_global_id"))):
            raise ValueError("Dine-In cancellation return effect conflicts with cancellation")
        parsed_effects.append(item)
    parsed["effects"] = parsed_effects
    return parsed


def _upsert_restaurant_dine_in_cancellation(session, event, _event_row, device):
    p = _dine_in_cancellation_payload(event)
    placement = session.scalar(select(RestaurantDineInPlacementProjection).where(RestaurantDineInPlacementProjection.company_id == device.company_id, RestaurantDineInPlacementProjection.placement_global_id == p["source_placement_global_id"]))
    if placement is None:
        raise RetryableDependencyError("Dine-In source placement has not arrived")
    if placement.branch_id != device.branch_id or placement.order_global_id != p["order_global_id"]:
        raise ValueError("Dine-In cancellation placement relationship conflicts")
    source = session.scalar(select(RestaurantDineInPlacementLineProjection).where(RestaurantDineInPlacementLineProjection.company_id == device.company_id, RestaurantDineInPlacementLineProjection.placement_global_id == p["source_placement_global_id"], RestaurantDineInPlacementLineProjection.order_line_global_id == p["source_order_line_global_id"]))
    if source is None:
        raise ValueError("Dine-In cancellation source line conflicts with placement")
    if source.branch_id != device.branch_id or source.product_global_id != p["product_global_id"] or source.inventory_mode_at_placement != p["inventory_mode_at_placement"]:
        raise ValueError("Dine-In cancellation source line relationship conflicts")
    _quick_sale_reference(session, RestaurantProductProfileProjection, RestaurantProductProfileProjection.product_global_id, p["product_global_id"], device, "Cancellation Product")
    existing = session.scalar(select(RestaurantDineInCancellationProjection).where(RestaurantDineInCancellationProjection.company_id == device.company_id, RestaurantDineInCancellationProjection.cancellation_global_id == p["cancellation_global_id"]))
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != event.payload:
            raise ValueError("Dine-In cancellation immutable identity conflicts")
        return None
    for effect in p["effects"]:
        _quick_sale_reference(session, RestaurantWarehouseConfigProjection, RestaurantWarehouseConfigProjection.warehouse_global_id, effect["warehouse_global_id"], device, "Cancellation Warehouse")
        prior = session.scalar(select(RestaurantDineInCancellationInventoryEffectProjection).where(RestaurantDineInCancellationInventoryEffectProjection.company_id == device.company_id, RestaurantDineInCancellationInventoryEffectProjection.effect_key == effect["effect_key"]))
        if prior is not None:
            raise ValueError("Dine-In cancellation effect identity conflicts")
        restored = sum((row.quantity_delta for row in session.scalars(select(RestaurantDineInCancellationInventoryEffectProjection).where(RestaurantDineInCancellationInventoryEffectProjection.company_id == device.company_id, RestaurantDineInCancellationInventoryEffectProjection.source_placement_global_id == p["source_placement_global_id"], RestaurantDineInCancellationInventoryEffectProjection.source_order_line_global_id == p["source_order_line_global_id"])).all()), Decimal("0"))
        if restored + effect["quantity_delta"] > source.quantity_placed:
            raise ValueError("Dine-In cancellation would over-restore the placed quantity")
    session.add(RestaurantDineInCancellationProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id, created_event_id=str(event.event_id), payload=dict(event.payload), **{key:p[key] for key in ("cancellation_global_id", "order_global_id", "source_order_line_global_id", "source_placement_global_id", "product_global_id", "quantity", "inventory_mode_at_placement", "disposition", "preparation_state_at_approval", "approved_at_utc")}))
    for effect in p["effects"]:
        raw = dict(event.payload["inventory_effects"][0])
        columns = {key: value for key, value in effect.items() if key != "effect_type"}
        session.add(RestaurantDineInCancellationInventoryEffectProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id, event_id=str(event.event_id), cancellation_global_id=p["cancellation_global_id"], occurred_at_utc=p["approved_at_utc"], payload=raw, **columns))


def _upsert_restaurant_dine_in_settlement(session, event, _event_row, device):
    if str(event.entity_type) != "RESTAURANT_DINE_IN_SETTLEMENT" or not isinstance(event.payload, dict) or set(event.payload) != DINE_IN_SETTLEMENT_FIELDS:
        raise ValueError("Dine-In settlement payload does not match contract v1")
    p = event.payload
    parsed = {key: _quick_sale_uuid(p[key], key) for key in ("settlement_global_id", "order_global_id", "bill_global_id", "floor_global_id", "table_global_id")}
    parsed["settled_at_utc"] = _quick_sale_timestamp(p["settled_at_utc"], "Settlement timestamp")
    parsed["kitchen_override_used"] = p["kitchen_override_used"]
    parsed["kitchen_override_reason"] = p["kitchen_override_reason"]
    if str(event.entity_global_id) != parsed["settlement_global_id"] or not isinstance(parsed["kitchen_override_used"], bool) or (parsed["kitchen_override_used"] != bool(parsed["kitchen_override_reason"])):
        raise ValueError("Dine-In settlement values are invalid")
    if parsed["kitchen_override_reason"] is not None and (not isinstance(parsed["kitchen_override_reason"], str) or len(parsed["kitchen_override_reason"]) > 2000):
        raise ValueError("Dine-In settlement override reason is invalid")
    order = session.scalar(select(RestaurantDineInOrderProjection).where(RestaurantDineInOrderProjection.company_id == device.company_id, RestaurantDineInOrderProjection.order_global_id == parsed["order_global_id"]))
    if order is None: raise RetryableDependencyError("Dine-In order placement has not arrived")
    bill = session.scalar(select(RestaurantDineInBillProjection).where(RestaurantDineInBillProjection.company_id == device.company_id, RestaurantDineInBillProjection.bill_global_id == parsed["bill_global_id"]))
    if bill is None: raise RetryableDependencyError("Dine-In bill has not arrived")
    if (order.branch_id != device.branch_id or bill.branch_id != device.branch_id or bill.order_global_id != parsed["order_global_id"] or order.floor_global_id != parsed["floor_global_id"] or order.table_global_id != parsed["table_global_id"]):
        raise ValueError("Dine-In settlement parent relationship conflicts")
    existing = session.scalar(select(RestaurantDineInSettlementProjection).where(RestaurantDineInSettlementProjection.company_id == device.company_id, RestaurantDineInSettlementProjection.settlement_global_id == parsed["settlement_global_id"]))
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != p: raise ValueError("Dine-In settlement immutable identity conflicts")
        return None
    session.add(RestaurantDineInSettlementProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id, created_event_id=str(event.event_id), payload=dict(p), **parsed))


def _upsert_restaurant_dine_in_refund(session, event, _event_row, device):
    if str(event.entity_type) != "RESTAURANT_DINE_IN_REFUND" or not isinstance(event.payload, dict) or set(event.payload) != DINE_IN_REFUND_FIELDS:
        raise ValueError("Dine-In refund payload does not match contract v1")
    p = event.payload
    parsed = {key: _quick_sale_uuid(p[key], key) for key in ("refund_global_id", "order_global_id", "bill_global_id", "payment_global_id")}
    for key in ("split_global_id", "customer_global_id", "pos_session_global_id"):
        parsed[key] = _quick_sale_uuid(p[key], key) if p[key] is not None else None
    if str(event.entity_global_id) != parsed["refund_global_id"]: raise ValueError("Dine-In refund entity identity is invalid")
    parsed["refund_method"] = str(p["refund_method"] or "").upper()
    parsed["amount"] = _quick_sale_decimal(p["amount"], "Refund amount", money=True, positive=True)
    parsed["refunded_at_utc"] = _quick_sale_timestamp(p["refunded_at_utc"], "Refund timestamp")
    if parsed["refund_method"] not in ("CASH", "CARD", "BANK") or not isinstance(p["reason"], str) or not p["reason"].strip():
        raise ValueError("Dine-In refund values are invalid")
    if parsed["refund_method"] in ("CARD", "BANK") and not str(p["external_reference"] or "").strip():
        raise ValueError("Card and Bank refunds require external evidence")
    if (parsed["refund_method"] == "CASH") != bool(parsed["pos_session_global_id"]):
        raise ValueError("Dine-In refund cash-session relationship is invalid")
    payment = session.scalar(select(RestaurantDineInPaymentProjection).where(RestaurantDineInPaymentProjection.company_id == device.company_id, RestaurantDineInPaymentProjection.payment_global_id == parsed["payment_global_id"]))
    bill = session.scalar(select(RestaurantDineInBillProjection).where(RestaurantDineInBillProjection.company_id == device.company_id, RestaurantDineInBillProjection.bill_global_id == parsed["bill_global_id"]))
    settled = session.scalar(select(RestaurantDineInSettlementProjection).where(RestaurantDineInSettlementProjection.company_id == device.company_id, RestaurantDineInSettlementProjection.order_global_id == parsed["order_global_id"]))
    if payment is None or bill is None or settled is None: raise RetryableDependencyError("Dine-In refund parent evidence has not arrived")
    if (payment.branch_id != device.branch_id or bill.branch_id != device.branch_id or settled.branch_id != device.branch_id
            or payment.bill_global_id != parsed["bill_global_id"] or payment.order_global_id != parsed["order_global_id"]
            or bill.order_global_id != parsed["order_global_id"] or payment.payment_method != parsed["refund_method"]):
        raise ValueError("Dine-In refund parent relationship conflicts")
    if parsed["split_global_id"] != payment.payload.get("split_global_id"):
        raise ValueError("Dine-In refund split relationship conflicts")
    existing = session.scalar(select(RestaurantDineInRefundProjection).where(RestaurantDineInRefundProjection.company_id == device.company_id, RestaurantDineInRefundProjection.refund_global_id == parsed["refund_global_id"]))
    if existing:
        if existing.branch_id != device.branch_id or existing.payload != p: raise ValueError("Dine-In refund immutable identity conflicts")
        return None
    refunded = sum((row.amount for row in session.scalars(select(RestaurantDineInRefundProjection).where(RestaurantDineInRefundProjection.company_id == device.company_id, RestaurantDineInRefundProjection.payment_global_id == parsed["payment_global_id"])).all()), Decimal("0"))
    if refunded + parsed["amount"] > payment.amount: raise ValueError("Dine-In refund exceeds original payment ceiling")
    session.add(RestaurantDineInRefundProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id,
        payload=dict(p), **parsed))


def _upsert_restaurant_dine_in_correction(session, event, _event_row, device):
    if str(event.entity_type) != "RESTAURANT_DINE_IN_CORRECTION" or not isinstance(event.payload, dict) or set(event.payload) != DINE_IN_CORRECTION_FIELDS:
        raise ValueError("Dine-In correction payload does not match contract v1")
    p = event.payload
    parsed = {key: _quick_sale_uuid(p[key], key) for key in ("correction_global_id", "order_global_id", "bill_global_id")}
    for key in ("customer_credit_payment_global_id", "receivable_adjustment_global_id"):
        parsed[key] = _quick_sale_uuid(p[key], key) if p[key] is not None else None
    if str(event.entity_global_id) != parsed["correction_global_id"]: raise ValueError("Dine-In correction entity identity is invalid")
    for key in ("original_total", "corrected_total", "settlement_difference"):
        parsed[key] = _quick_sale_decimal(p[key], key, money=True)
    if parsed["original_total"] < 0 or parsed["corrected_total"] < 0:
        raise ValueError("Dine-In correction totals are invalid")
    if parsed["settlement_difference"] != parsed["corrected_total"] - parsed["original_total"]:
        raise ValueError("Dine-In correction settlement difference conflicts")
    parsed["corrected_at_utc"] = _quick_sale_timestamp(p["corrected_at_utc"], "Correction timestamp")
    if not isinstance(p["reason"], str) or not p["reason"].strip(): raise ValueError("Dine-In correction reason is invalid")
    bill = session.scalar(select(RestaurantDineInBillProjection).where(RestaurantDineInBillProjection.company_id == device.company_id, RestaurantDineInBillProjection.bill_global_id == parsed["bill_global_id"]))
    settled = session.scalar(select(RestaurantDineInSettlementProjection).where(RestaurantDineInSettlementProjection.company_id == device.company_id, RestaurantDineInSettlementProjection.order_global_id == parsed["order_global_id"]))
    if bill is None or settled is None: raise RetryableDependencyError("Dine-In correction parent evidence has not arrived")
    if bill.branch_id != device.branch_id or settled.branch_id != device.branch_id or bill.order_global_id != parsed["order_global_id"] or bill.total_amount != parsed["original_total"]:
        raise ValueError("Dine-In correction parent relationship conflicts")
    if parsed["customer_credit_payment_global_id"]:
        payment = session.scalar(select(RestaurantDineInPaymentProjection).where(RestaurantDineInPaymentProjection.company_id == device.company_id, RestaurantDineInPaymentProjection.payment_global_id == parsed["customer_credit_payment_global_id"]))
        if payment is None: raise RetryableDependencyError("Dine-In Customer Credit payment has not arrived")
        if payment.branch_id != device.branch_id or payment.bill_global_id != parsed["bill_global_id"] or payment.payment_method != "CUSTOMER_CREDIT": raise ValueError("Dine-In correction Customer Credit relationship conflicts")
    existing = session.scalar(select(RestaurantDineInCorrectionProjection).where(RestaurantDineInCorrectionProjection.company_id == device.company_id, RestaurantDineInCorrectionProjection.correction_global_id == parsed["correction_global_id"]))
    if existing:
        if existing.branch_id != device.branch_id or existing.payload != p: raise ValueError("Dine-In correction immutable identity conflicts")
        return None
    session.add(RestaurantDineInCorrectionProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id, payload=dict(p), **parsed))


def _quick_sale_returned_payload(event):
    """Validate a reported local Standard/Batch return without mutating Cloud stock."""
    if str(event.entity_type) != "RESTAURANT_QUICK_SALE_RETURN":
        raise ValueError("Quick Sale return entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != QUICK_SALE_RETURNED_FIELDS:
        raise ValueError("Quick Sale return payload does not match contract v1")
    return_gid = _quick_sale_uuid(payload["return_global_id"], "Return global identity")
    sale_gid = _quick_sale_uuid(payload["original_sale_global_id"], "Original Sale global identity")
    if str(event.entity_global_id) != return_gid or str(payload["source"] or "").upper() != "QUICK_SALE":
        raise ValueError("Quick Sale return identity is invalid")
    returned_at = _quick_sale_timestamp(payload["returned_at_utc"], "Quick Sale return timestamp")
    if not isinstance(payload["lines"], list) or not payload["lines"]:
        raise ValueError("Quick Sale return lines are invalid")
    lines, by_line = [], {}
    for line in payload["lines"]:
        if not isinstance(line, dict) or set(line) != QUICK_SALE_RETURN_LINE_FIELDS:
            raise ValueError("Quick Sale return line payload does not match contract v1")
        line_gid = _quick_sale_uuid(line["original_sale_line_global_id"], "Return source line identity")
        if line_gid in by_line:
            raise ValueError("Quick Sale return line identity is duplicated")
        product_gid = _quick_sale_uuid(line["product_global_id"], "Return product global identity")
        warehouse_gid = _quick_sale_uuid(line["warehouse_global_id"], "Return warehouse global identity")
        quantity = _quick_sale_decimal(line["quantity"], "Return quantity", positive=True)
        amount = _quick_sale_decimal(line["return_amount"], "Return amount", money=True)
        mode = str(line["inventory_mode_at_sale"] or "").upper()
        reason = str(line["reason"] or "")
        if mode not in ("STANDARD", "BATCH") or amount < 0 or len(reason) > 2000:
            raise ValueError("Quick Sale return line values are invalid")
        parsed = {"original_sale_line_global_id": line_gid, "product_global_id": product_gid,
                  "warehouse_global_id": warehouse_gid, "quantity": quantity, "return_amount": amount,
                  "inventory_mode_at_sale": mode, "reason": reason}
        lines.append(parsed); by_line[line_gid] = parsed
    if not isinstance(payload["inventory_effects"], list) or len(payload["inventory_effects"]) != len(lines):
        raise ValueError("Quick Sale return inventory effects are invalid")
    effects, seen_effects = [], set()
    for effect in payload["inventory_effects"]:
        if not isinstance(effect, dict) or set(effect) != QUICK_SALE_RETURN_EFFECT_FIELDS:
            raise ValueError("Quick Sale return inventory effect payload does not match contract v1")
        key = str(effect["effect_key"] or "").strip()
        source_gid = _quick_sale_uuid(effect["source_sale_line_global_id"], "Return effect source line identity")
        product_gid = _quick_sale_uuid(effect["product_global_id"], "Return effect product identity")
        warehouse_gid = _quick_sale_uuid(effect["warehouse_global_id"], "Return effect warehouse identity")
        quantity_delta = _quick_sale_decimal(effect["quantity_delta"], "Return effect quantity", positive=True)
        source = by_line.get(source_gid)
        if (not key or len(key) > 160 or key in seen_effects or str(effect["effect_kind"] or "").upper() != "RETURN_STOCK" or
                source is None or product_gid != source["product_global_id"] or warehouse_gid != source["warehouse_global_id"] or
                quantity_delta != source["quantity"] or key != return_gid + ":" + source_gid + ":RETURN_STOCK"):
            raise ValueError("Quick Sale return inventory effect is invalid")
        seen_effects.add(key)
        effects.append({"effect_key": key, "source_sale_line_global_id": source_gid,
                        "warehouse_global_id": warehouse_gid, "product_global_id": product_gid,
                        "quantity_delta": quantity_delta, "effect_kind": "RETURN_STOCK"})
    return {"return_global_id": return_gid, "original_sale_global_id": sale_gid, "returned_at_utc": returned_at,
            "lines": lines, "effects": effects}


def _upsert_restaurant_quick_sale_returned(session, event, event_row, device):
    """Project a local return fact.  This deliberately never calls stock/payment services."""
    payload = _quick_sale_returned_payload(event)
    sale = session.scalar(select(RestaurantQuickSaleProjection).where(
        RestaurantQuickSaleProjection.company_id == device.company_id,
        RestaurantQuickSaleProjection.sale_global_id == payload["original_sale_global_id"],
    ))
    if sale is None:
        raise RetryableDependencyError("Quick Sale completed fact has not arrived")
    if sale.branch_id != device.branch_id:
        raise ValueError("Quick Sale return parent is outside the authenticated branch")
    original_lines = {row.sale_line_global_id: row for row in session.scalars(select(RestaurantQuickSaleLineProjection).where(
        RestaurantQuickSaleLineProjection.company_id == device.company_id,
        RestaurantQuickSaleLineProjection.sale_global_id == payload["original_sale_global_id"],
    )).all()}
    for line in payload["lines"]:
        original = original_lines.get(line["original_sale_line_global_id"])
        if (original is None or original.branch_id != device.branch_id or original.product_global_id != line["product_global_id"] or
                original.warehouse_global_id != line["warehouse_global_id"] or original.inventory_mode_at_sale != line["inventory_mode_at_sale"]):
            raise ValueError("Quick Sale return does not match its immutable parent line")
        _quick_sale_reference(session, RestaurantProductProfileProjection,
                              RestaurantProductProfileProjection.product_global_id, line["product_global_id"], device, "Return Product")
        _quick_sale_reference(session, RestaurantWarehouseConfigProjection,
                              RestaurantWarehouseConfigProjection.warehouse_global_id, line["warehouse_global_id"], device, "Return Warehouse")
        previous = session.scalars(select(RestaurantQuickSaleReturnLineProjection).where(
            RestaurantQuickSaleReturnLineProjection.company_id == device.company_id,
            RestaurantQuickSaleReturnLineProjection.original_sale_global_id == payload["original_sale_global_id"],
            RestaurantQuickSaleReturnLineProjection.original_sale_line_global_id == line["original_sale_line_global_id"],
        )).all()
        used = sum((Decimal(str(row.quantity)) for row in previous), Decimal("0"))
        if used + line["quantity"] > Decimal(str(original.quantity)):
            raise ValueError("Quick Sale return exceeds the original sold quantity")
    existing = session.scalar(select(RestaurantQuickSaleReturnProjection).where(
        RestaurantQuickSaleReturnProjection.company_id == device.company_id,
        RestaurantQuickSaleReturnProjection.return_global_id == payload["return_global_id"],
    ))
    raw_payload = dict(event.payload)
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != raw_payload:
            raise ValueError("Quick Sale return immutable identity conflicts")
        return None
    row = RestaurantQuickSaleReturnProjection(company_id=device.company_id, branch_id=device.branch_id,
        return_global_id=payload["return_global_id"], original_sale_global_id=payload["original_sale_global_id"],
        returned_at_utc=payload["returned_at_utc"], created_event_id=str(event.event_id), payload=raw_payload)
    session.add(row)
    for line in payload["lines"]:
        data = {key: (str(value) if isinstance(value, Decimal) else value) for key, value in line.items()}
        session.add(RestaurantQuickSaleReturnLineProjection(company_id=device.company_id, branch_id=device.branch_id,
            return_global_id=payload["return_global_id"], original_sale_global_id=payload["original_sale_global_id"],
            data=data, **line))
    for effect in payload["effects"]:
        effect_payload = {key: (str(value) if isinstance(value, Decimal) else value) for key, value in effect.items()}
        session.add(RestaurantQuickSaleReturnInventoryEffectProjection(company_id=device.company_id, branch_id=device.branch_id,
            event_id=str(event.event_id), return_global_id=payload["return_global_id"],
            original_sale_global_id=payload["original_sale_global_id"], occurred_at_utc=payload["returned_at_utc"],
            payload=effect_payload, **effect))
    return None


def _quick_sale_voided_payload(event):
    """Validate an immutable local void fact; this function never changes stock."""
    if str(event.entity_type) != "RESTAURANT_QUICK_SALE_VOID":
        raise ValueError("Quick Sale void entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != QUICK_SALE_VOIDED_FIELDS:
        raise ValueError("Quick Sale void payload does not match contract v1")
    void_gid = _quick_sale_uuid(payload["void_global_id"], "Void global identity")
    sale_gid = _quick_sale_uuid(payload["original_sale_global_id"], "Original Sale global identity")
    if str(event.entity_global_id) != void_gid or str(payload["source"] or "").upper() != "QUICK_SALE":
        raise ValueError("Quick Sale void identity is invalid")
    voided_at = _quick_sale_timestamp(payload["voided_at_utc"], "Quick Sale void timestamp")
    reason = str(payload["reason"] or "")
    if len(reason) > 2000 or not isinstance(payload["inventory_effects"], list):
        raise ValueError("Quick Sale void values are invalid")
    effects, seen = [], set()
    for effect in payload["inventory_effects"]:
        if not isinstance(effect, dict):
            raise ValueError("Quick Sale void inventory effect is invalid")
        mode = str(effect.get("inventory_mode_at_sale") or "").upper()
        expected = QUICK_SALE_VOID_MTO_EFFECT_FIELDS if mode == "MADE_TO_ORDER" else QUICK_SALE_VOID_STOCK_EFFECT_FIELDS
        if set(effect) != expected:
            raise ValueError("Quick Sale void inventory effect does not match contract v1")
        key = str(effect["effect_key"] or "").strip()
        source = _quick_sale_uuid(effect["source_sale_line_global_id"], "Void source line identity")
        product = _quick_sale_uuid(effect["product_global_id"], "Void product identity")
        warehouse = _quick_sale_uuid(effect["warehouse_global_id"], "Void warehouse identity")
        quantity = _quick_sale_decimal(effect["quantity_delta"], "Void effect quantity", positive=True)
        kind = str(effect["effect_kind"] or "").upper()
        if not key or len(key) > 160 or key in seen:
            raise ValueError("Quick Sale void effect identity is invalid")
        if mode in ("STANDARD", "BATCH"):
            if kind != "VOID_RETURN_STOCK" or key != void_gid + ":" + source + ":VOID_RETURN_STOCK":
                raise ValueError("Quick Sale void stock effect is invalid")
            parsed = {"effect_key": key, "source_sale_line_global_id": source, "product_global_id": product,
                      "warehouse_global_id": warehouse, "quantity_delta": quantity, "effect_kind": kind,
                      "inventory_mode_at_sale": mode, "recipe_global_id": None, "recipe_version_number": None}
        elif mode == "MADE_TO_ORDER":
            recipe = _quick_sale_uuid(effect["recipe_global_id"], "Void recipe identity")
            try:
                version = int(effect["recipe_version_number"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Quick Sale void recipe version is invalid") from exc
            if kind != "VOID_MTO_INGREDIENT_RESTORE" or version <= 0 or not key.startswith(void_gid + ":" + source + ":MTO:"):
                raise ValueError("Quick Sale void made-to-order effect is invalid")
            parsed = {"effect_key": key, "source_sale_line_global_id": source, "product_global_id": product,
                      "warehouse_global_id": warehouse, "quantity_delta": quantity, "effect_kind": kind,
                      "inventory_mode_at_sale": mode, "recipe_global_id": recipe, "recipe_version_number": version}
        else:
            raise ValueError("Quick Sale void inventory mode is invalid")
        seen.add(key); effects.append(parsed)
    return {"void_global_id": void_gid, "original_sale_global_id": sale_gid, "voided_at_utc": voided_at,
            "reason": reason, "effects": effects}


def _upsert_restaurant_quick_sale_voided(session, event, event_row, device):
    """Project an exact local void fact without calling Cloud inventory/payment services."""
    payload = _quick_sale_voided_payload(event)
    raw_payload = dict(event.payload)
    existing = session.scalar(select(RestaurantQuickSaleVoidProjection).where(
        RestaurantQuickSaleVoidProjection.company_id == device.company_id,
        RestaurantQuickSaleVoidProjection.void_global_id == payload["void_global_id"],
    ))
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != raw_payload:
            raise ValueError("Quick Sale void immutable identity conflicts")
        return None
    sale = session.scalar(select(RestaurantQuickSaleProjection).where(
        RestaurantQuickSaleProjection.company_id == device.company_id,
        RestaurantQuickSaleProjection.sale_global_id == payload["original_sale_global_id"],
    ))
    if sale is None:
        raise RetryableDependencyError("Quick Sale completed fact has not arrived")
    if sale.branch_id != device.branch_id:
        raise ValueError("Quick Sale void parent is outside the authenticated branch")
    already_voided = session.scalar(select(RestaurantQuickSaleVoidProjection).where(
        RestaurantQuickSaleVoidProjection.company_id == device.company_id,
        RestaurantQuickSaleVoidProjection.original_sale_global_id == payload["original_sale_global_id"],
    ))
    if already_voided is not None:
        raise ValueError("Quick Sale already has a different void fact")
    original_lines = {row.sale_line_global_id: row for row in session.scalars(select(RestaurantQuickSaleLineProjection).where(
        RestaurantQuickSaleLineProjection.company_id == device.company_id,
        RestaurantQuickSaleLineProjection.sale_global_id == payload["original_sale_global_id"],
    )).all()}
    parent_mto = set()
    for effect in session.scalars(select(RestaurantQuickSaleInventoryEffectProjection).where(
        RestaurantQuickSaleInventoryEffectProjection.company_id == device.company_id,
        RestaurantQuickSaleInventoryEffectProjection.sale_global_id == payload["original_sale_global_id"],
    )).all():
        if effect.effect_kind == "MTO_INGREDIENT_CONSUMPTION":
            parent_mto.add((effect.source_sale_line_global_id, effect.product_global_id, effect.warehouse_global_id,
                            effect.recipe_global_id, int(effect.recipe_version_number or 0), abs(Decimal(str(effect.quantity_delta)))))
    prior_returns = {}
    for returned in session.scalars(select(RestaurantQuickSaleReturnLineProjection).where(
        RestaurantQuickSaleReturnLineProjection.company_id == device.company_id,
        RestaurantQuickSaleReturnLineProjection.original_sale_global_id == payload["original_sale_global_id"],
    )).all():
        prior_returns[returned.original_sale_line_global_id] = prior_returns.get(returned.original_sale_line_global_id, Decimal("0")) + Decimal(str(returned.quantity))
    seen_stock, supplied_mto = set(), set()
    for effect in payload["effects"]:
        original = original_lines.get(effect["source_sale_line_global_id"])
        if original is None or original.branch_id != device.branch_id:
            raise ValueError("Quick Sale void does not match its immutable parent line")
        if original.inventory_mode_at_sale != effect["inventory_mode_at_sale"]:
            raise ValueError("Quick Sale void effect does not match its immutable parent line")
        if effect["inventory_mode_at_sale"] in ("STANDARD", "BATCH"):
            if (original.product_global_id != effect["product_global_id"] or
                    original.warehouse_global_id != effect["warehouse_global_id"]):
                raise ValueError("Quick Sale void stock effect does not match its immutable parent line")
            source = effect["source_sale_line_global_id"]
            if source in seen_stock:
                raise ValueError("Quick Sale void duplicates a stock source line")
            seen_stock.add(source)
            if prior_returns.get(source, Decimal("0")) + effect["quantity_delta"] > Decimal(str(original.quantity)):
                raise ValueError("Quick Sale void exceeds the original sold quantity")
        else:
            key = (effect["source_sale_line_global_id"], effect["product_global_id"], effect["warehouse_global_id"],
                   effect["recipe_global_id"], effect["recipe_version_number"], effect["quantity_delta"])
            if key not in parent_mto or key in supplied_mto:
                raise ValueError("Quick Sale void made-to-order effect does not match original consumption")
            supplied_mto.add(key)
    if supplied_mto != parent_mto:
        raise ValueError("Quick Sale void must restore every original made-to-order consumption effect")
    row = RestaurantQuickSaleVoidProjection(company_id=device.company_id, branch_id=device.branch_id,
        void_global_id=payload["void_global_id"], original_sale_global_id=payload["original_sale_global_id"],
        voided_at_utc=payload["voided_at_utc"], reason=payload["reason"], created_event_id=str(event.event_id), payload=raw_payload)
    session.add(row)
    for effect in payload["effects"]:
        effect_payload = {key: (str(value) if isinstance(value, Decimal) else value) for key, value in effect.items()}
        session.add(RestaurantQuickSaleVoidInventoryEffectProjection(company_id=device.company_id, branch_id=device.branch_id,
            event_id=str(event.event_id), void_global_id=payload["void_global_id"], original_sale_global_id=payload["original_sale_global_id"],
            occurred_at_utc=payload["voided_at_utc"], payload=effect_payload, **effect))
    return None


def _upsert_restaurant_quick_sale_refund_recorded(session, event, event_row, device):
    """Project immutable local refund evidence only; never issue a refund or cash command."""
    if str(event.entity_type) != "RESTAURANT_QUICK_SALE_REFUND" or not isinstance(event.payload, dict) or set(event.payload) != QUICK_SALE_REFUND_FIELDS:
        raise ValueError("Quick Sale refund payload does not match contract v1")
    p = event.payload
    gid = _quick_sale_uuid(p["refund_global_id"], "Refund global identity")
    sale_gid = _quick_sale_uuid(p["original_sale_global_id"], "Original Sale global identity")
    if str(event.entity_global_id) != gid:
        raise ValueError("Quick Sale refund identity is invalid")
    ret = _quick_sale_uuid(p["related_return_global_id"], "Related Return") if p["related_return_global_id"] else None
    void = _quick_sale_uuid(p["related_void_global_id"], "Related Void") if p["related_void_global_id"] else None
    if bool(ret) == bool(void):
        raise ValueError("Refund must reference exactly one reversal")
    method = str(p["refund_method"] or "").upper()
    amount = _quick_sale_decimal(p["amount"], "Refund amount", money=True, positive=True)
    if method not in ("CASH", "CARD", "BANK"):
        raise ValueError("Refund method is invalid")
    if method in ("CARD", "BANK") and not str(p["external_reference"] or "").strip():
        raise ValueError("Refund reference is required")
    refunded_at = _quick_sale_timestamp(p["refunded_at_utc"], "Refund timestamp")
    sale = session.scalar(select(RestaurantQuickSaleProjection).where(
        RestaurantQuickSaleProjection.company_id == device.company_id,
        RestaurantQuickSaleProjection.sale_global_id == sale_gid,
    ))
    if sale is None:
        raise RetryableDependencyError("Quick Sale completed fact has not arrived")
    if sale.branch_id != device.branch_id:
        raise ValueError("Refund parent is outside authenticated branch")
    related_return = None
    related_void = None
    if ret:
        related_return = session.scalar(select(RestaurantQuickSaleReturnProjection).where(
            RestaurantQuickSaleReturnProjection.company_id == device.company_id,
            RestaurantQuickSaleReturnProjection.return_global_id == ret,
        ))
        if related_return is None:
            raise RetryableDependencyError("Quick Sale return fact has not arrived")
        if (related_return.branch_id != device.branch_id or
                related_return.original_sale_global_id != sale_gid):
            raise ValueError("Refund Return does not belong to the original Sale")
    else:
        related_void = session.scalar(select(RestaurantQuickSaleVoidProjection).where(
            RestaurantQuickSaleVoidProjection.company_id == device.company_id,
            RestaurantQuickSaleVoidProjection.void_global_id == void,
        ))
        if related_void is None:
            raise RetryableDependencyError("Quick Sale void fact has not arrived")
        if (related_void.branch_id != device.branch_id or
                related_void.original_sale_global_id != sale_gid):
            raise ValueError("Refund Void does not belong to the original Sale")
    old = session.scalar(select(RestaurantQuickSaleRefundProjection).where(
        RestaurantQuickSaleRefundProjection.company_id == device.company_id,
        RestaurantQuickSaleRefundProjection.refund_global_id == gid,
    ))
    if old:
        if old.payload != dict(p) or old.branch_id != device.branch_id:
            raise ValueError("Quick Sale refund immutable identity conflicts")
        return None

    # A Return authorizes only its immutable returned amount.  A Void authorizes
    # the remaining Sale amount after all accepted Return facts, so a partial
    # Return followed by Void cannot create a second claim on the same money.
    return_lines = session.scalars(select(RestaurantQuickSaleReturnLineProjection).where(
        RestaurantQuickSaleReturnLineProjection.company_id == device.company_id,
        RestaurantQuickSaleReturnLineProjection.branch_id == device.branch_id,
        RestaurantQuickSaleReturnLineProjection.original_sale_global_id == sale_gid,
    )).all()
    returned_total = sum((Decimal(str(row.return_amount)) for row in return_lines), Decimal("0"))
    if ret:
        specific_authority = sum((Decimal(str(row.return_amount)) for row in return_lines
                                  if row.return_global_id == ret), Decimal("0"))
    else:
        specific_authority = Decimal(str(sale.net_total)) - returned_total
    if specific_authority <= 0:
        raise ValueError("Refund reversal has no remaining financial authority")
    prior = session.scalars(select(RestaurantQuickSaleRefundProjection).where(
        RestaurantQuickSaleRefundProjection.company_id == device.company_id,
        RestaurantQuickSaleRefundProjection.branch_id == device.branch_id,
        RestaurantQuickSaleRefundProjection.original_sale_global_id == sale_gid,
    )).all()
    specific_refunded = sum((Decimal(str(row.amount)) for row in prior
                             if row.related_return_global_id == ret and row.related_void_global_id == void), Decimal("0"))
    # With a Void the accepted reversal authority is the entire sale once; with
    # returns alone it is the aggregate of those accepted return facts.
    total_authority = Decimal(str(sale.net_total)) if related_void else returned_total
    total_refunded = sum((Decimal(str(row.amount)) for row in prior), Decimal("0"))
    if specific_refunded + amount > specific_authority or total_refunded + amount > total_authority:
        raise ValueError("Refund amount exceeds accepted reversal authority")

    drawer_effect = p["drawer_effect"]
    parsed_drawer_effect = None
    if method == "CASH":
        if not isinstance(drawer_effect, dict) or set(drawer_effect) != {"effect_key", "direction", "amount", "session_global_id"}:
            raise ValueError("Cash refund drawer effect does not match contract v1")
        key = str(drawer_effect["effect_key"] or "").strip()
        direction = str(drawer_effect["direction"] or "").upper()
        session_gid = _quick_sale_uuid(drawer_effect["session_global_id"], "Refund drawer session identity")
        effect_amount = _quick_sale_decimal(drawer_effect["amount"], "Refund drawer amount", money=True, positive=True)
        if key != gid + ":DRAWER_OUT" or direction != "OUT" or effect_amount != amount:
            raise ValueError("Cash refund drawer effect is invalid")
        parsed_drawer_effect = {"effect_key": key, "direction": direction, "amount": effect_amount,
                                "session_global_id": session_gid}
    elif drawer_effect is not None:
        raise ValueError("Card and Bank refunds cannot include a drawer effect")

    session.add(RestaurantQuickSaleRefundProjection(
        company_id=device.company_id, branch_id=device.branch_id, refund_global_id=gid,
        original_sale_global_id=sale_gid, related_return_global_id=ret, related_void_global_id=void,
        refund_method=method, amount=amount, refunded_at_utc=refunded_at, payload=dict(p),
    ))
    if parsed_drawer_effect:
        session.add(RestaurantQuickSaleRefundDrawerEffectProjection(
            company_id=device.company_id, branch_id=device.branch_id, event_id=str(event.event_id),
            refund_global_id=gid, effect_key=parsed_drawer_effect["effect_key"],
            session_global_id=parsed_drawer_effect["session_global_id"], direction="OUT",
            amount=parsed_drawer_effect["amount"], occurred_at_utc=refunded_at,
            payload=dict(drawer_effect),
        ))
    return None


def _upsert_restaurant_quick_sale_corrected(session, event, event_row, device):
    """Project a relationship only; never perform a sale, void, refund, or cash action."""
    if (str(event.entity_type) != "RESTAURANT_QUICK_SALE_CORRECTION" or
            not isinstance(event.payload, dict) or set(event.payload) != QUICK_SALE_CORRECTED_FIELDS):
        raise ValueError("Quick Sale correction payload does not match contract v1")
    payload = dict(event.payload)
    correction_gid = _quick_sale_uuid(payload["correction_global_id"], "Correction global identity")
    original_gid = _quick_sale_uuid(payload["original_sale_global_id"], "Original Sale global identity")
    replacement_gid = _quick_sale_uuid(payload["replacement_sale_global_id"], "Replacement Sale global identity")
    if str(event.entity_global_id) != correction_gid or original_gid == replacement_gid:
        raise ValueError("Quick Sale correction identity is invalid")
    reason = str(payload["reason"] or "")
    if len(reason) > 2000:
        raise ValueError("Quick Sale correction reason is too long")
    corrected_at = _quick_sale_timestamp(payload["corrected_at_utc"], "Correction timestamp")
    original_total = _quick_sale_decimal(payload["original_total"], "Original correction total", money=True)
    replacement_total = _quick_sale_decimal(payload["replacement_total"], "Replacement correction total", money=True)
    difference = _quick_sale_decimal(payload["settlement_difference"], "Correction settlement difference", money=True)
    existing = session.scalar(select(RestaurantQuickSaleCorrectionProjection).where(
        RestaurantQuickSaleCorrectionProjection.company_id == device.company_id,
        RestaurantQuickSaleCorrectionProjection.correction_global_id == correction_gid,
    ))
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != payload:
            raise ValueError("Quick Sale correction immutable identity conflicts")
        return None
    original = session.scalar(select(RestaurantQuickSaleProjection).where(
        RestaurantQuickSaleProjection.company_id == device.company_id,
        RestaurantQuickSaleProjection.sale_global_id == original_gid,
    ))
    replacement = session.scalar(select(RestaurantQuickSaleProjection).where(
        RestaurantQuickSaleProjection.company_id == device.company_id,
        RestaurantQuickSaleProjection.sale_global_id == replacement_gid,
    ))
    void = session.scalar(select(RestaurantQuickSaleVoidProjection).where(
        RestaurantQuickSaleVoidProjection.company_id == device.company_id,
        RestaurantQuickSaleVoidProjection.original_sale_global_id == original_gid,
    ))
    if original is None or replacement is None or void is None:
        raise RetryableDependencyError("Quick Sale correction parent facts have not arrived")
    if (original.branch_id != device.branch_id or replacement.branch_id != device.branch_id or
            void.branch_id != device.branch_id):
        raise ValueError("Quick Sale correction parent is outside authenticated branch")
    if (Decimal(str(original.net_total)) != original_total or
            Decimal(str(replacement.net_total)) != replacement_total):
        raise ValueError("Quick Sale correction totals do not match immutable parent facts")
    existing_original = session.scalar(select(RestaurantQuickSaleCorrectionProjection).where(
        RestaurantQuickSaleCorrectionProjection.company_id == device.company_id,
        RestaurantQuickSaleCorrectionProjection.original_sale_global_id == original_gid,
    ))
    existing_replacement = session.scalar(select(RestaurantQuickSaleCorrectionProjection).where(
        RestaurantQuickSaleCorrectionProjection.company_id == device.company_id,
        RestaurantQuickSaleCorrectionProjection.replacement_sale_global_id == replacement_gid,
    ))
    if existing_original is not None or existing_replacement is not None:
        raise ValueError("Quick Sale correction lifecycle conflicts with immutable relationship")
    session.add(RestaurantQuickSaleCorrectionProjection(
        company_id=device.company_id, branch_id=device.branch_id, correction_global_id=correction_gid,
        original_sale_global_id=original_gid, replacement_sale_global_id=replacement_gid,
        reason=reason, corrected_at_utc=corrected_at, original_total=original_total,
        replacement_total=replacement_total, settlement_difference=difference,
        created_event_id=str(event.event_id), payload=payload,
    ))
    return None


def _upsert_master(session, event, device):
    entity_type, active = MASTER_TYPES[event.event_type]
    row = session.scalar(select(MasterProjection).where(
        MasterProjection.company_id == device.company_id,
        MasterProjection.entity_type == entity_type,
        MasterProjection.global_id == str(event.entity_global_id),
    ))
    if row is None:
        row = MasterProjection(company_id=device.company_id, branch_id=device.branch_id,
            entity_type=entity_type, global_id=str(event.entity_global_id), name="",
            attributes={}, is_active=active)
        session.add(row)
    payload = dict(event.payload)
    payload.pop("stock_quantity", None)
    payload.pop("opening_quantity", None)
    row.name = str(payload.get("name") or row.name or "")
    row.attributes = payload
    row.is_active = active
    row.updated_at_utc = now_utc()


def _replace_lines(session, event, device, parent_type, parent_gid, lines):
    session.execute(delete(FinancialLine).where(
        FinancialLine.company_id == device.company_id,
        FinancialLine.parent_type == parent_type,
        FinancialLine.parent_global_id == parent_gid,
    ))
    for index, line in enumerate(lines):
        line_gid = str(line.get("line_global_id") or f"{parent_gid}:{index}")
        session.add(FinancialLine(company_id=device.company_id, parent_type=parent_type,
            parent_global_id=parent_gid, line_global_id=line_gid,
            product_global_id=line.get("product_global_id"), quantity=_number(line, "quantity", "quantity_returned"),
            amount=_number(line, "net_amount", "line_total", "refund_amount"), data=dict(line)))


def _movement(session, event_row, device, product_gid, movement_type, delta, metadata):
    if not product_gid or Decimal(str(delta or 0)) == 0:
        return
    session.add(StockMovement(company_id=device.company_id, branch_id=device.branch_id,
        event_id=event_row.event_id, product_global_id=str(product_gid),
        movement_type=movement_type, quantity_delta=Decimal(str(delta)),
        occurred_at_utc=event_row.occurred_at_utc, metadata_json=metadata))


def _upsert_financial(session, event, event_row, device):
    payload = dict(event.payload)
    entity_type = str(event.entity_type).upper()
    gid = str(event.entity_global_id)
    row = session.scalar(select(FinancialProjection).where(
        FinancialProjection.company_id == device.company_id,
        FinancialProjection.entity_type == entity_type,
        FinancialProjection.global_id == gid,
    ))
    if row is None:
        row = FinancialProjection(company_id=device.company_id, branch_id=device.branch_id,
            entity_type=entity_type, global_id=gid, status="ACTIVE", projection={})
        session.add(row)
    row.projection = payload
    row.document_number = str(payload.get("invoice_number") or payload.get("purchase_number") or payload.get("payment_number") or "")
    row.amount = _number(payload, "net_total", "grand_total", "amount", "total_amount")
    if event.event_type.endswith("VOIDED") or event.event_type == "PURCHASE_CANCELLED": row.status = "VOIDED"
    elif event.event_type.endswith("RETURNED"): row.status = "RETURNED"
    else: row.status = str(payload.get("status") or "ACTIVE")
    row.updated_at_utc = now_utc()

    lines = payload.get("lines") or []
    if event.event_type in ("SALE_CREATED", "PURCHASE_CREATED", "PURCHASE_UPDATED"):
        _replace_lines(session, event, device, entity_type, gid, lines)
    if event.event_type == "SALE_CREATED":
        for line in lines: _movement(session,event_row,device,line.get("product_global_id"),"SALE",-_number(line,"quantity"),dict(line))
    elif event.event_type == "SALE_RETURNED":
        for line in lines: _movement(session,event_row,device,line.get("product_global_id"),"RETURN",_number(line,"quantity_returned"),dict(line))
    elif event.event_type == "SALE_VOIDED":
        for line in payload.get("stock_reversals",[]): _movement(session,event_row,device,line.get("product_global_id"),"SALE_VOID",_number(line,"quantity"),dict(line))
    elif event.event_type == "PURCHASE_CREATED":
        for line in lines: _movement(session,event_row,device,line.get("product_global_id"),"PURCHASE",_number(line,"quantity"),dict(line))
    elif event.event_type == "PURCHASE_UPDATED":
        for line in payload.get("stock_deltas",[]): _movement(session,event_row,device,line.get("product_global_id"),"PURCHASE_UPDATE",_number(line,"quantity_delta"),dict(line))
    elif event.event_type == "PURCHASE_CANCELLED":
        for line in lines: _movement(session,event_row,device,line.get("product_global_id"),"PURCHASE_CANCEL",-_number(line,"quantity"),dict(line))
    elif event.event_type == "STOCK_ADJUSTED":
        _movement(session,event_row,device,payload.get("product_global_id"),"ADJUSTMENT",_number(payload,"quantity_delta"),payload)
    elif event.event_type == "LOAN_CREATED":
        _movement(session,event_row,device,payload.get("product_global_id"),"LOAN",-_number(payload,"quantity"),payload)
    elif event.event_type == "LOAN_VOIDED":
        _movement(session,event_row,device,payload.get("product_global_id"),"LOAN_VOID",_number(payload,"stock_quantity_restored"),payload)


def _expense_uuid(value, label):
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(label + " is invalid") from exc


def _expense_timestamp(value, label):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(label + " is invalid") from exc
    if parsed.tzinfo is None:
        raise ValueError(label + " must include UTC offset")
    return parsed.astimezone(timezone.utc)


def _expense_created_payload(event):
    if str(event.entity_type) != "RESTAURANT_EXPENSE":
        raise ValueError("Expense entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != EXPENSE_CREATED_FIELDS:
        raise ValueError("Expense created payload does not match contract v1")
    gid = _expense_uuid(payload["expense_global_id"], "Expense global identity")
    if str(event.entity_global_id) != gid:
        raise ValueError("Expense entity identity is invalid")
    corrects = payload["corrects_expense_global_id"]
    if corrects is not None:
        corrects = _expense_uuid(corrects, "Corrected Expense global identity")
    try:
        amount = Decimal(str(payload["amount"])).quantize(Decimal("0.01"))
    except (TypeError, ValueError, ArithmeticError):
        raise ValueError("Expense amount is invalid")
    category = str(payload["category"] or "").strip(); description = str(payload["description"] or "").strip()
    payment_method = str(payload["payment_method"] or "").strip().upper(); expense_date = str(payload["expense_date"] or "").strip()
    if (not category or len(category) > 160 or len(description) > 10000 or not payment_method or len(payment_method) > 40 or
            len(expense_date) > 32 or amount < 0 or amount > Decimal("9999999999999999.99")):
        raise ValueError("Expense created values are invalid")
    return {"expense_global_id": gid, "category": category, "description": description, "amount": amount,
            "payment_method": payment_method, "expense_date": expense_date,
            "created_at_utc": _expense_timestamp(payload["created_at_utc"], "Expense created timestamp"),
            "corrects_expense_global_id": corrects}


def _expense_voided_payload(event):
    if str(event.entity_type) != "RESTAURANT_EXPENSE":
        raise ValueError("Expense entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != EXPENSE_VOIDED_FIELDS:
        raise ValueError("Expense voided payload does not match contract v1")
    gid = _expense_uuid(payload["expense_global_id"], "Expense global identity")
    if str(event.entity_global_id) != gid:
        raise ValueError("Expense entity identity is invalid")
    replacement = payload["replacement_expense_global_id"]
    if replacement is not None:
        replacement = _expense_uuid(replacement, "Replacement Expense global identity")
    reason = str(payload["void_reason"] or "").strip()
    if len(reason) > 10000:
        raise ValueError("Expense void reason is invalid")
    return {"expense_global_id": gid, "voided_at_utc": _expense_timestamp(payload["voided_at_utc"], "Expense void timestamp"),
            "void_reason": reason, "replacement_expense_global_id": replacement}


def _expense_corrected_payload(event):
    if str(event.entity_type) != "RESTAURANT_EXPENSE":
        raise ValueError("Expense entity type is invalid")
    payload = event.payload
    if not isinstance(payload, dict) or set(payload) != EXPENSE_CORRECTED_FIELDS:
        raise ValueError("Expense corrected payload does not match contract v1")
    original = _expense_uuid(payload["original_expense_global_id"], "Original Expense global identity")
    replacement = _expense_uuid(payload["replacement_expense_global_id"], "Replacement Expense global identity")
    if str(event.entity_global_id) != replacement or original == replacement:
        raise ValueError("Expense correction entity linkage is invalid")
    reason = str(payload["correction_reason"] or "").strip()
    if len(reason) > 10000:
        raise ValueError("Expense correction reason is invalid")
    return {"original_expense_global_id": original, "replacement_expense_global_id": replacement,
            "correction_reason": reason,
            "corrected_at_utc": _expense_timestamp(payload["corrected_at_utc"], "Expense correction timestamp")}


def _record_expense_fact(session, event, device, expense_global_id, fact_type, occurred_at_utc, related=None):
    session.add(RestaurantExpenseFact(company_id=device.company_id, branch_id=device.branch_id,
        event_id=str(event.event_id), expense_global_id=expense_global_id, fact_type=fact_type,
        related_expense_global_id=related, occurred_at_utc=occurred_at_utc, payload=dict(event.payload)))


def _upsert_restaurant_expense_created(session, event, _event_row, device):
    payload = _expense_created_payload(event)
    row = session.scalar(select(RestaurantExpenseProjection).where(
        RestaurantExpenseProjection.company_id == device.company_id,
        RestaurantExpenseProjection.expense_global_id == payload["expense_global_id"]))
    if row is not None:
        same = all(getattr(row, key) == payload[key] for key in ("category", "description", "amount", "payment_method", "expense_date", "corrects_expense_global_id"))
        if row.branch_id != device.branch_id or not same:
            raise ValueError("Expense created fact conflicts with immutable identity")
        return None
    session.add(RestaurantExpenseProjection(company_id=device.company_id, branch_id=device.branch_id,
        status="ACTIVE", source_created_at_utc=payload["created_at_utc"], created_event_id=str(event.event_id), **{key: payload[key] for key in ("expense_global_id", "category", "description", "amount", "payment_method", "expense_date", "corrects_expense_global_id")}))
    _record_expense_fact(session, event, device, payload["expense_global_id"], "CREATED", payload["created_at_utc"], payload["corrects_expense_global_id"])
    return None


def _upsert_restaurant_expense_voided(session, event, _event_row, device):
    payload = _expense_voided_payload(event)
    row = session.scalar(select(RestaurantExpenseProjection).where(RestaurantExpenseProjection.company_id == device.company_id, RestaurantExpenseProjection.expense_global_id == payload["expense_global_id"]))
    if row is None:
        raise RetryableDependencyError("Expense created fact has not arrived")
    if row.branch_id != device.branch_id:
        raise ValueError("Expense void branch scope conflicts")
    if row.status == "VOIDED":
        if row.voided_at_utc == payload["voided_at_utc"] and row.void_reason == payload["void_reason"] and row.replacement_expense_global_id == payload["replacement_expense_global_id"]:
            return None
        raise ValueError("Expense void fact conflicts with immutable lifecycle")
    row.status = "VOIDED"; row.voided_at_utc = payload["voided_at_utc"]; row.void_reason = payload["void_reason"]
    row.replacement_expense_global_id = payload["replacement_expense_global_id"]; row.updated_at_utc = now_utc()
    _record_expense_fact(session, event, device, payload["expense_global_id"], "VOIDED", payload["voided_at_utc"], payload["replacement_expense_global_id"])
    return None


def _upsert_restaurant_expense_corrected(session, event, _event_row, device):
    payload = _expense_corrected_payload(event)
    original = session.scalar(select(RestaurantExpenseProjection).where(RestaurantExpenseProjection.company_id == device.company_id, RestaurantExpenseProjection.expense_global_id == payload["original_expense_global_id"]))
    replacement = session.scalar(select(RestaurantExpenseProjection).where(RestaurantExpenseProjection.company_id == device.company_id, RestaurantExpenseProjection.expense_global_id == payload["replacement_expense_global_id"]))
    if original is None or replacement is None:
        raise RetryableDependencyError("Expense correction parent facts have not arrived")
    if original.branch_id != device.branch_id or replacement.branch_id != device.branch_id:
        raise ValueError("Expense correction branch scope conflicts")
    if original.status != "VOIDED" or original.replacement_expense_global_id != replacement.expense_global_id or replacement.corrects_expense_global_id != original.expense_global_id:
        raise RetryableDependencyError("Expense correction lifecycle dependencies have not arrived")
    existing = session.scalar(select(RestaurantExpenseFact).where(RestaurantExpenseFact.company_id == device.company_id, RestaurantExpenseFact.fact_type == "CORRECTED", RestaurantExpenseFact.expense_global_id == payload["replacement_expense_global_id"]))
    if existing is not None:
        if existing.payload == dict(event.payload):
            return None
        raise ValueError("Expense correction fact conflicts with immutable lifecycle")
    _record_expense_fact(session, event, device, payload["replacement_expense_global_id"], "CORRECTED", payload["corrected_at_utc"], payload["original_expense_global_id"])
    return None


_INVENTORY_EVENT_KINDS = {
    "RESTAURANT_INVENTORY_ADJUSTMENT_COMMITTED": ("RESTAURANT_INVENTORY_OPERATION", {"RESTOCK", "ADJUST", "OPENING_STOCK"}),
    "RESTAURANT_INVENTORY_TRANSFER_COMMITTED": ("RESTAURANT_INVENTORY_TRANSFER", {"TRANSFER"}),
    "RESTAURANT_INVENTORY_DAMAGE_RECORDED": ("RESTAURANT_INVENTORY_DAMAGE", {"DAMAGE"}),
    "RESTAURANT_INVENTORY_COUNT_RECONCILED": ("RESTAURANT_INVENTORY_COUNT", {"PHYSICAL_COUNT"}),
    "RESTAURANT_KITCHEN_PRODUCTION_COMMITTED": ("RESTAURANT_KITCHEN_PRODUCTION", {"KITCHEN_PRODUCTION"}),
    "RESTAURANT_KITCHEN_WASTAGE_RECORDED": ("RESTAURANT_KITCHEN_WASTAGE", {"KITCHEN_WASTAGE"}),
}


def _inventory_fact_payload(event):
    """Validate explicit immutable reporting effects, never calculate stock."""
    expected_entity, allowed_kinds = _INVENTORY_EVENT_KINDS[str(event.event_type)]
    if str(event.entity_type) != expected_entity or not isinstance(event.payload, dict):
        raise ValueError("Inventory fact entity or payload is invalid")
    payload = event.payload
    required = {"operation_global_id", "operation_kind", "reference", "committed_at_utc", "inventory_effects"}
    if not required.issubset(payload) or not set(payload).issubset(required | {
            "reason", "notes", "prior_quantity", "physical_quantity", "recipe_global_id",
            "recipe_version_global_id", "produced_quantity"}):
        raise ValueError("Inventory fact payload does not match contract v1")
    operation_gid = _quick_sale_uuid(payload["operation_global_id"], "Inventory operation identity")
    if str(event.entity_global_id) != operation_gid:
        raise ValueError("Inventory fact entity identity is invalid")
    kind = str(payload["operation_kind"] or "").upper()
    if kind not in allowed_kinds:
        raise ValueError("Inventory fact operation kind is invalid")
    reference = str(payload["reference"] or "").strip()
    committed = _quick_sale_timestamp(payload["committed_at_utc"], "Inventory fact timestamp")
    if not reference or len(reference) > 160 or not isinstance(payload["inventory_effects"], list) or not payload["inventory_effects"]:
        raise ValueError("Inventory fact evidence is invalid")
    effects, keys = [], set()
    for raw in payload["inventory_effects"]:
        if not isinstance(raw, dict) or set(raw) != {"effect_key", "warehouse_global_id", "product_global_id", "quantity_delta", "effect_kind"}:
            raise ValueError("Inventory effect payload does not match contract v1")
        key = str(raw["effect_key"] or "").strip()
        if not key or len(key) > 160 or key in keys or not key.startswith(operation_gid + ":"):
            raise ValueError("Inventory effect identity is invalid")
        quantity = _quick_sale_decimal(raw["quantity_delta"], "Inventory effect quantity")
        if quantity == 0:
            raise ValueError("Inventory effect quantity is invalid")
        effect_kind = str(raw["effect_kind"] or "").upper()
        if not effect_kind or len(effect_kind) > 60:
            raise ValueError("Inventory effect kind is invalid")
        effects.append({"effect_key": key,
            "warehouse_global_id": _quick_sale_uuid(raw["warehouse_global_id"], "Inventory warehouse identity"),
            "product_global_id": _quick_sale_uuid(raw["product_global_id"], "Inventory product identity"),
            "quantity_delta": quantity, "effect_kind": effect_kind})
        keys.add(key)
    # A transfer must be balanced; all other Step 1 facts are source evidence
    # with intentionally signed effects (production has both signs).
    if kind == "TRANSFER" and sum((effect["quantity_delta"] for effect in effects), Decimal("0")) != 0:
        raise ValueError("Transfer inventory effects must balance")
    if kind == "KITCHEN_PRODUCTION":
        for field in ("recipe_global_id", "recipe_version_global_id", "produced_quantity"):
            if field not in payload:
                raise ValueError("Production committed evidence is incomplete")
        _quick_sale_uuid(payload["recipe_global_id"], "Production recipe identity")
        _quick_sale_uuid(payload["recipe_version_global_id"], "Production recipe version identity")
        if _quick_sale_decimal(payload["produced_quantity"], "Production quantity", positive=True) <= 0:
            raise ValueError("Production quantity is invalid")
    return {"operation_global_id": operation_gid, "operation_kind": kind, "reference": reference,
            "committed_at_utc": committed, "effects": effects}


def _upsert_restaurant_inventory_fact(session, event, _event_row, device):
    parsed = _inventory_fact_payload(event)
    for effect in parsed["effects"]:
        _quick_sale_reference(session, RestaurantWarehouseConfigProjection,
                              RestaurantWarehouseConfigProjection.warehouse_global_id,
                              effect["warehouse_global_id"], device, "Inventory-effect Warehouse")
        _quick_sale_reference(session, RestaurantProductProfileProjection,
                              RestaurantProductProfileProjection.product_global_id,
                              effect["product_global_id"], device, "Inventory-effect Product")
    existing = session.scalar(select(RestaurantInventoryOperationProjection).where(
        RestaurantInventoryOperationProjection.company_id == device.company_id,
        RestaurantInventoryOperationProjection.operation_global_id == parsed["operation_global_id"]))
    raw_payload = dict(event.payload)
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != raw_payload or existing.event_type != str(event.event_type):
            raise ValueError("Inventory operation immutable identity conflicts")
        return None
    for effect in parsed["effects"]:
        prior = session.scalar(select(RestaurantInventoryEffectProjection).where(
            RestaurantInventoryEffectProjection.company_id == device.company_id,
            RestaurantInventoryEffectProjection.effect_key == effect["effect_key"]))
        if prior is not None:
            raise ValueError("Inventory effect identity conflicts")
    session.add(RestaurantInventoryOperationProjection(company_id=device.company_id, branch_id=device.branch_id,
        device_id=device.id, event_type=str(event.event_type), created_event_id=str(event.event_id),
        payload=raw_payload, **{key: parsed[key] for key in ("operation_global_id", "operation_kind", "reference", "committed_at_utc")}))
    for effect in parsed["effects"]:
        effect_payload = {key: (str(value) if isinstance(value, Decimal) else value) for key, value in effect.items()}
        session.add(RestaurantInventoryEffectProjection(company_id=device.company_id, branch_id=device.branch_id,
            device_id=device.id, event_id=str(event.event_id), operation_global_id=parsed["operation_global_id"],
            occurred_at_utc=parsed["committed_at_utc"], payload=effect_payload, **effect))
    return None


_PURCHASE_RECEIVED_FIELDS = frozenset(("purchase_global_id", "vendor_global_id", "purchase_number",
    "bill_date", "status", "subtotal", "discount", "additional_charges", "grand_total",
    "initial_paid_amount", "payable_amount", "committed_at_utc", "lines", "inventory_effects",
    "payable_effects"))
_PURCHASE_CORRECTION_FIELDS = frozenset(("correction_global_id", "purchase_global_id",
    "original_vendor_global_id", "new_vendor_global_id", "purchase_number", "corrected_at_utc",
    "grand_total", "payable_amount", "lines", "inventory_effects", "payable_effects"))
_PURCHASE_CANCELLATION_FIELDS = frozenset(("cancellation_global_id", "purchase_global_id",
    "vendor_global_id", "purchase_number", "cancelled_at_utc", "inventory_effects", "payable_effects"))
_VENDOR_PAYMENT_FIELDS = frozenset(("vendor_payment_global_id", "vendor_global_id", "payment_number",
    "payment_date", "payment_method", "amount", "unallocated_amount", "recorded_at_utc", "allocations"))


def _purchase_effects(raw_effects, kind, fact_gid):
    if not isinstance(raw_effects, list):
        raise ValueError("Purchase effects are invalid")
    effects, keys = [], set()
    for raw in raw_effects:
        allowed = {"effect_key", "product_global_id", "warehouse_global_id", "quantity_delta", "effect_kind", "purchase_line_global_id"}
        if not isinstance(raw, dict) or not set(raw).issubset(allowed) or not {"effect_key", "product_global_id", "warehouse_global_id", "quantity_delta", "effect_kind"}.issubset(raw):
            raise ValueError("Purchase inventory effect payload does not match contract v1")
        effect_key = str(raw["effect_key"] or "").strip()
        if not effect_key or len(effect_key) > 160 or effect_key in keys:
            raise ValueError("Purchase inventory effect identity is invalid")
        quantity = _quick_sale_decimal(raw["quantity_delta"], "Purchase inventory quantity")
        if quantity == 0 or (kind == "RECEIVED" and quantity <= 0) or (kind == "CANCELLED" and quantity >= 0):
            raise ValueError("Purchase inventory effect quantity is invalid")
        effect_kind = str(raw["effect_kind"] or "").strip().upper()
        if not effect_kind or len(effect_kind) > 60:
            raise ValueError("Purchase inventory effect kind is invalid")
        parsed = {"effect_key": effect_key,
            "product_global_id": _quick_sale_uuid(raw["product_global_id"], "Purchase product identity"),
            "warehouse_global_id": _quick_sale_uuid(raw["warehouse_global_id"], "Purchase warehouse identity"),
            "quantity_delta": quantity, "effect_kind": effect_kind, "fact_global_id": fact_gid}
        if raw.get("purchase_line_global_id") is not None:
            parsed["purchase_line_global_id"] = _quick_sale_uuid(raw["purchase_line_global_id"], "Purchase line identity")
        effects.append(parsed); keys.add(effect_key)
    return effects


def _purchase_payable_effects(raw_effects, fact_gid, purchase_gid, kind):
    if not isinstance(raw_effects, list):
        raise ValueError("Purchase payable effects are invalid")
    effects, keys = [], set()
    for raw in raw_effects:
        if not isinstance(raw, dict) or set(raw) != {"effect_key", "vendor_global_id", "amount_delta", "effect_kind"}:
            raise ValueError("Purchase payable effect payload does not match contract v1")
        effect_key = str(raw["effect_key"] or "").strip()
        amount = _quick_sale_decimal(raw["amount_delta"], "Purchase payable amount", money=True)
        if not effect_key or len(effect_key) > 160 or effect_key in keys or amount == 0:
            raise ValueError("Purchase payable effect is invalid")
        if kind == "RECEIVED" and amount < 0 or kind == "CANCELLED" and amount > 0:
            raise ValueError("Purchase payable effect sign is invalid")
        effect_kind = str(raw["effect_kind"] or "").strip().upper()
        if not effect_kind or len(effect_kind) > 60:
            raise ValueError("Purchase payable effect kind is invalid")
        effects.append({"effect_key": effect_key, "vendor_global_id": _quick_sale_uuid(raw["vendor_global_id"], "Purchase Vendor identity"),
                        "amount_delta": amount, "effect_kind": effect_kind, "fact_global_id": fact_gid,
                        "purchase_global_id": purchase_gid})
        keys.add(effect_key)
    return effects


def _purchase_lines(raw_lines):
    if not isinstance(raw_lines, list) or not raw_lines:
        raise ValueError("Purchase lines are invalid")
    lines, ids = [], set()
    expected = {"purchase_line_global_id", "product_global_id", "warehouse_global_id", "quantity", "unit", "purchase_price", "discount", "tax", "line_total"}
    for raw in raw_lines:
        if not isinstance(raw, dict) or set(raw) != expected:
            raise ValueError("Purchase line payload does not match contract v1")
        line_gid = _quick_sale_uuid(raw["purchase_line_global_id"], "Purchase line identity")
        quantity = _quick_sale_decimal(raw["quantity"], "Purchase quantity", positive=True)
        price = _quick_sale_decimal(raw["purchase_price"], "Purchase price", money=True)
        discount = _quick_sale_decimal(raw["discount"], "Purchase line discount", money=True)
        tax = _quick_sale_decimal(raw["tax"], "Purchase line tax", money=True)
        total = _quick_sale_decimal(raw["line_total"], "Purchase line total", money=True)
        unit = str(raw["unit"] or "").strip()
        if line_gid in ids or not unit or len(unit) > 100 or price < 0 or discount < 0 or tax < 0 or total < 0 or (quantity * price - discount + tax).quantize(Decimal("0.01")) != total:
            raise ValueError("Purchase line values are invalid")
        lines.append({"purchase_line_global_id": line_gid, "product_global_id": _quick_sale_uuid(raw["product_global_id"], "Purchase product identity"),
                      "warehouse_global_id": _quick_sale_uuid(raw["warehouse_global_id"], "Purchase warehouse identity"),
                      "quantity": quantity, "unit": unit, "purchase_price": price, "discount": discount, "tax": tax, "line_total": total})
        ids.add(line_gid)
    return lines


def _purchase_parent(session, device, purchase_gid):
    row = session.scalar(select(RestaurantPurchaseProjection).where(
        RestaurantPurchaseProjection.company_id == device.company_id,
        RestaurantPurchaseProjection.purchase_global_id == purchase_gid))
    if row is None:
        raise RetryableDependencyError("Purchase received fact has not arrived")
    if row.branch_id != device.branch_id:
        raise ValueError("Purchase reference is outside the authenticated branch")
    return row


def _purchase_effective_vendor(session, device, purchase_gid, initial_vendor_gid):
    correction = session.scalar(select(RestaurantPurchaseFactProjection).where(
        RestaurantPurchaseFactProjection.company_id == device.company_id,
        RestaurantPurchaseFactProjection.purchase_global_id == purchase_gid,
        RestaurantPurchaseFactProjection.fact_kind == "CORRECTED").order_by(RestaurantPurchaseFactProjection.id.desc()))
    if correction is None:
        return initial_vendor_gid
    return str(correction.payload["new_vendor_global_id"])


def _purchase_validate_references(session, device, vendor_ids, lines, effects):
    for vendor_gid in set(vendor_ids):
        _quick_sale_reference(session, RestaurantVendorProfileProjection,
                              RestaurantVendorProfileProjection.vendor_global_id, vendor_gid, device, "Vendor")
    for row in list(lines) + list(effects):
        _quick_sale_reference(session, RestaurantProductProfileProjection,
                              RestaurantProductProfileProjection.product_global_id, row["product_global_id"], device, "Purchase Product")
        _quick_sale_reference(session, RestaurantWarehouseConfigProjection,
                              RestaurantWarehouseConfigProjection.warehouse_global_id, row["warehouse_global_id"], device, "Purchase Warehouse")


def _purchase_assert_effect_keys_unused(session, device, inventory_effects, payable_effects):
    for effect in inventory_effects:
        if session.scalar(select(RestaurantPurchaseInventoryEffectProjection).where(
                RestaurantPurchaseInventoryEffectProjection.company_id == device.company_id,
                RestaurantPurchaseInventoryEffectProjection.effect_key == effect["effect_key"])) is not None:
            raise ValueError("Purchase inventory effect identity conflicts")
    for effect in payable_effects:
        if session.scalar(select(RestaurantPurchasePayableEffectProjection).where(
                RestaurantPurchasePayableEffectProjection.company_id == device.company_id,
                RestaurantPurchasePayableEffectProjection.effect_key == effect["effect_key"])) is not None:
            raise ValueError("Purchase payable effect identity conflicts")


def _record_purchase_effects(session, event, device, inventory_effects, payable_effects):
    for effect in inventory_effects:
        session.add(RestaurantPurchaseInventoryEffectProjection(company_id=device.company_id, branch_id=device.branch_id,
            payload={key: (str(value) if isinstance(value, Decimal) else value) for key, value in effect.items()}, **effect))
    for effect in payable_effects:
        session.add(RestaurantPurchasePayableEffectProjection(company_id=device.company_id, branch_id=device.branch_id,
            payload={key: (str(value) if isinstance(value, Decimal) else value) for key, value in effect.items()}, **effect))


def _upsert_restaurant_purchase_received(session, event, _event_row, device):
    payload = event.payload
    if str(event.entity_type) != "RESTAURANT_PURCHASE" or not isinstance(payload, dict) or set(payload) != _PURCHASE_RECEIVED_FIELDS:
        raise ValueError("Purchase received payload does not match contract v1")
    purchase_gid = _quick_sale_uuid(payload["purchase_global_id"], "Purchase identity")
    if str(event.entity_global_id) != purchase_gid or str(payload["status"]).upper() != "ACTIVE":
        raise ValueError("Purchase received identity or status is invalid")
    vendor_gid = _quick_sale_uuid(payload["vendor_global_id"], "Purchase Vendor identity")
    committed = _quick_sale_timestamp(payload["committed_at_utc"], "Purchase received timestamp")
    number = str(payload["purchase_number"] or "").strip()
    if not number or len(number) > 120:
        raise ValueError("Purchase number is invalid")
    subtotal = _quick_sale_decimal(payload["subtotal"], "Purchase subtotal", money=True)
    discount = _quick_sale_decimal(payload["discount"], "Purchase discount", money=True)
    charges = _quick_sale_decimal(payload["additional_charges"], "Purchase charges", money=True)
    total = _quick_sale_decimal(payload["grand_total"], "Purchase total", money=True)
    initial_paid = _quick_sale_decimal(payload["initial_paid_amount"], "Purchase initial paid amount", money=True)
    payable = _quick_sale_decimal(payload["payable_amount"], "Purchase payable", money=True)
    lines = _purchase_lines(payload["lines"])
    if subtotal < 0 or discount < 0 or charges < 0 or total < 0 or initial_paid < 0 or payable < 0 or subtotal - discount + charges != total or initial_paid + payable != total or sum((line["line_total"] for line in lines), Decimal("0")) != subtotal:
        raise ValueError("Purchase commercial totals are invalid")
    effects = _purchase_effects(payload["inventory_effects"], "RECEIVED", purchase_gid)
    payables = _purchase_payable_effects(payload["payable_effects"], purchase_gid, purchase_gid, "RECEIVED")
    if sum((row["amount_delta"] for row in payables), Decimal("0")) != payable:
        raise ValueError("Purchase payable evidence does not match committed balance")
    _purchase_validate_references(session, device, [vendor_gid], lines, effects)
    existing = session.scalar(select(RestaurantPurchaseProjection).where(RestaurantPurchaseProjection.company_id == device.company_id, RestaurantPurchaseProjection.purchase_global_id == purchase_gid))
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != dict(payload):
            raise ValueError("Purchase received immutable identity conflicts")
        return None
    _purchase_assert_effect_keys_unused(session, device, effects, payables)
    session.add(RestaurantPurchaseProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id,
        purchase_global_id=purchase_gid, vendor_global_id=vendor_gid, purchase_number=number, committed_at_utc=committed, payload=dict(payload)))
    session.add(RestaurantPurchaseFactProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id,
        fact_global_id=purchase_gid, purchase_global_id=purchase_gid, fact_kind="RECEIVED", committed_at_utc=committed, payload=dict(payload)))
    _record_purchase_effects(session, event, device, effects, payables)
    return None


def _upsert_restaurant_purchase_correction(session, event, _event_row, device):
    payload = event.payload
    if str(event.entity_type) != "RESTAURANT_PURCHASE_CORRECTION" or not isinstance(payload, dict) or set(payload) != _PURCHASE_CORRECTION_FIELDS:
        raise ValueError("Purchase correction payload does not match contract v1")
    fact_gid = _quick_sale_uuid(payload["correction_global_id"], "Purchase correction identity")
    purchase_gid = _quick_sale_uuid(payload["purchase_global_id"], "Purchase identity")
    if str(event.entity_global_id) != fact_gid:
        raise ValueError("Purchase correction entity identity is invalid")
    parent = _purchase_parent(session, device, purchase_gid)
    old_vendor = _quick_sale_uuid(payload["original_vendor_global_id"], "Original Vendor identity")
    new_vendor = _quick_sale_uuid(payload["new_vendor_global_id"], "New Vendor identity")
    if _purchase_effective_vendor(session, device, purchase_gid, parent.vendor_global_id) != old_vendor:
        raise ValueError("Purchase correction Vendor relationship conflicts")
    committed = _quick_sale_timestamp(payload["corrected_at_utc"], "Purchase correction timestamp")
    lines = _purchase_lines(payload["lines"])
    total = _quick_sale_decimal(payload["grand_total"], "Purchase correction total", money=True)
    payable = _quick_sale_decimal(payload["payable_amount"], "Purchase correction payable", money=True)
    if total < 0 or payable < 0:
        raise ValueError("Purchase correction commercial values are invalid")
    effects = _purchase_effects(payload["inventory_effects"], "CORRECTED", fact_gid)
    payables = _purchase_payable_effects(payload["payable_effects"], fact_gid, purchase_gid, "CORRECTED")
    _purchase_validate_references(session, device, [old_vendor, new_vendor], lines, effects)
    existing = session.scalar(select(RestaurantPurchaseFactProjection).where(RestaurantPurchaseFactProjection.company_id == device.company_id, RestaurantPurchaseFactProjection.fact_global_id == fact_gid))
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != dict(payload):
            raise ValueError("Purchase correction immutable identity conflicts")
        return None
    _purchase_assert_effect_keys_unused(session, device, effects, payables)
    session.add(RestaurantPurchaseFactProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id,
        fact_global_id=fact_gid, purchase_global_id=purchase_gid, fact_kind="CORRECTED", committed_at_utc=committed, payload=dict(payload)))
    _record_purchase_effects(session, event, device, effects, payables)
    return None


def _upsert_restaurant_purchase_cancellation(session, event, _event_row, device):
    payload = event.payload
    if str(event.entity_type) != "RESTAURANT_PURCHASE_CANCELLATION" or not isinstance(payload, dict) or set(payload) != _PURCHASE_CANCELLATION_FIELDS:
        raise ValueError("Purchase cancellation payload does not match contract v1")
    fact_gid = _quick_sale_uuid(payload["cancellation_global_id"], "Purchase cancellation identity")
    purchase_gid = _quick_sale_uuid(payload["purchase_global_id"], "Purchase identity")
    if str(event.entity_global_id) != fact_gid:
        raise ValueError("Purchase cancellation entity identity is invalid")
    parent = _purchase_parent(session, device, purchase_gid)
    vendor_gid = _quick_sale_uuid(payload["vendor_global_id"], "Purchase Vendor identity")
    if _purchase_effective_vendor(session, device, purchase_gid, parent.vendor_global_id) != vendor_gid:
        raise ValueError("Purchase cancellation Vendor relationship conflicts")
    committed = _quick_sale_timestamp(payload["cancelled_at_utc"], "Purchase cancellation timestamp")
    effects = _purchase_effects(payload["inventory_effects"], "CANCELLED", fact_gid)
    payables = _purchase_payable_effects(payload["payable_effects"], fact_gid, purchase_gid, "CANCELLED")
    _purchase_validate_references(session, device, [vendor_gid], [], effects)
    if session.scalar(select(RestaurantPurchaseFactProjection).where(RestaurantPurchaseFactProjection.company_id == device.company_id, RestaurantPurchaseFactProjection.purchase_global_id == purchase_gid, RestaurantPurchaseFactProjection.fact_kind == "CANCELLED")) is not None:
        raise ValueError("Purchase cancellation conflicts with immutable lifecycle")
    _purchase_assert_effect_keys_unused(session, device, effects, payables)
    session.add(RestaurantPurchaseFactProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id,
        fact_global_id=fact_gid, purchase_global_id=purchase_gid, fact_kind="CANCELLED", committed_at_utc=committed, payload=dict(payload)))
    _record_purchase_effects(session, event, device, effects, payables)
    return None


def _upsert_restaurant_vendor_payment(session, event, _event_row, device):
    payload = event.payload
    if str(event.entity_type) != "RESTAURANT_VENDOR_PAYMENT" or not isinstance(payload, dict) or set(payload) != _VENDOR_PAYMENT_FIELDS:
        raise ValueError("Vendor Payment payload does not match contract v1")
    payment_gid = _quick_sale_uuid(payload["vendor_payment_global_id"], "Vendor Payment identity")
    if str(event.entity_global_id) != payment_gid:
        raise ValueError("Vendor Payment entity identity is invalid")
    vendor_gid = _quick_sale_uuid(payload["vendor_global_id"], "Vendor Payment Vendor identity")
    amount = _quick_sale_decimal(payload["amount"], "Vendor Payment amount", money=True, positive=True)
    unallocated = _quick_sale_decimal(payload["unallocated_amount"], "Vendor Payment unallocated amount", money=True)
    if unallocated < 0 or str(payload["payment_method"] or "").upper() not in {"CASH", "BANK", "OTHER"}:
        raise ValueError("Vendor Payment values are invalid")
    recorded = _quick_sale_timestamp(payload["recorded_at_utc"], "Vendor Payment timestamp")
    if not str(payload["payment_number"] or "").strip() or not str(payload["payment_date"] or "").strip() or not isinstance(payload["allocations"], list):
        raise ValueError("Vendor Payment fields are invalid")
    _quick_sale_reference(session, RestaurantVendorProfileProjection, RestaurantVendorProfileProjection.vendor_global_id, vendor_gid, device, "Vendor")
    allocations, allocation_ids, allocated_total = [], set(), Decimal("0")
    for raw in payload["allocations"]:
        if not isinstance(raw, dict) or set(raw) != {"allocation_global_id", "purchase_global_id", "allocated_amount"}:
            raise ValueError("Vendor Payment allocation payload does not match contract v1")
        allocation_gid = _quick_sale_uuid(raw["allocation_global_id"], "Vendor Payment allocation identity")
        purchase_gid = _quick_sale_uuid(raw["purchase_global_id"], "Vendor Payment Purchase identity")
        allocated = _quick_sale_decimal(raw["allocated_amount"], "Vendor Payment allocation amount", money=True, positive=True)
        if allocation_gid in allocation_ids:
            raise ValueError("Vendor Payment allocation identity is duplicated")
        parent = _purchase_parent(session, device, purchase_gid)
        if _purchase_effective_vendor(session, device, purchase_gid, parent.vendor_global_id) != vendor_gid:
            raise ValueError("Vendor Payment allocation Vendor relationship conflicts")
        allocations.append({"allocation_global_id": allocation_gid, "purchase_global_id": purchase_gid, "allocated_amount": allocated})
        allocation_ids.add(allocation_gid); allocated_total += allocated
    if allocated_total + unallocated != amount:
        raise ValueError("Vendor Payment allocations do not match the payment amount")
    existing = session.scalar(select(RestaurantVendorPaymentProjection).where(RestaurantVendorPaymentProjection.company_id == device.company_id, RestaurantVendorPaymentProjection.vendor_payment_global_id == payment_gid))
    if existing is not None:
        if existing.branch_id != device.branch_id or existing.payload != dict(payload):
            raise ValueError("Vendor Payment immutable identity conflicts")
        return None
    for allocation in allocations:
        prior = session.scalar(select(RestaurantVendorPaymentAllocationProjection).where(RestaurantVendorPaymentAllocationProjection.company_id == device.company_id, RestaurantVendorPaymentAllocationProjection.allocation_global_id == allocation["allocation_global_id"]))
        if prior is not None:
            raise ValueError("Vendor Payment allocation identity conflicts")
        payable = session.scalar(select(func.coalesce(func.sum(RestaurantPurchasePayableEffectProjection.amount_delta), 0)).where(RestaurantPurchasePayableEffectProjection.company_id == device.company_id, RestaurantPurchasePayableEffectProjection.purchase_global_id == allocation["purchase_global_id"]))
        already = session.scalar(select(func.coalesce(func.sum(RestaurantVendorPaymentAllocationProjection.allocated_amount), 0)).where(RestaurantVendorPaymentAllocationProjection.company_id == device.company_id, RestaurantVendorPaymentAllocationProjection.purchase_global_id == allocation["purchase_global_id"]))
        if Decimal(str(already or 0)) + allocation["allocated_amount"] > Decimal(str(payable or 0)):
            raise ValueError("Vendor Payment allocation exceeds accepted Purchase payable")
    session.add(RestaurantVendorPaymentProjection(company_id=device.company_id, branch_id=device.branch_id, device_id=device.id,
        vendor_payment_global_id=payment_gid, vendor_global_id=vendor_gid, amount=amount, unallocated_amount=unallocated,
        recorded_at_utc=recorded, payload=dict(payload)))
    for allocation in allocations:
        session.add(RestaurantVendorPaymentAllocationProjection(company_id=device.company_id, branch_id=device.branch_id,
            vendor_payment_global_id=payment_gid, **allocation))
    return None


def _upsert_restaurant_customer_payment(session, event, _event_row, device):
    p = event.payload
    required = {"customer_payment_global_id","customer_global_id","payment_number","payment_date","recorded_at_utc","payment_method","amount","unallocated_amount","reference","notes","recorded_by_user_global_id","pos_session_global_id","allocations"}
    if str(event.entity_type) != "RESTAURANT_CUSTOMER_PAYMENT" or not isinstance(p, dict) or set(p) != required:
        raise ValueError("Customer Payment payload does not match contract v1")
    gid=_quick_sale_uuid(p["customer_payment_global_id"],"Customer Payment identity")
    customer_gid=_quick_sale_uuid(p["customer_global_id"],"Customer identity")
    if str(event.entity_global_id)!=gid: raise ValueError("Customer Payment entity identity is invalid")
    _quick_sale_reference(session,RestaurantCustomerProfileProjection,RestaurantCustomerProfileProjection.customer_global_id,customer_gid,device,"Customer")
    amount=_quick_sale_decimal(p["amount"],"Customer Payment amount",money=True,positive=True); unallocated=_quick_sale_decimal(p["unallocated_amount"],"Customer Payment advance",money=True)
    if unallocated<0 or str(p["payment_method"] or "").upper() not in {"CASH","CARD","ONLINE","BANK","CHEQUE","OTHER"}: raise ValueError("Customer Payment values are invalid")
    allocations=[]; total=Decimal("0")
    if not isinstance(p["allocations"],list): raise ValueError("Customer Payment allocations are invalid")
    for raw in p["allocations"]:
        if not isinstance(raw,dict) or set(raw)!={"allocation_global_id","receivable_source_type","receivable_source_global_id","allocated_amount"}: raise ValueError("Customer Payment allocation payload is invalid")
        aid=_quick_sale_uuid(raw["allocation_global_id"],"Customer allocation identity"); st=str(raw["receivable_source_type"] or ""); sid=_quick_sale_uuid(raw["receivable_source_global_id"],"Customer allocation source identity"); value=_quick_sale_decimal(raw["allocated_amount"],"Customer allocation amount",money=True,positive=True)
        if st=="QUICK_SALE_CREDIT":
            source=session.scalar(select(RestaurantQuickSaleProjection).where(RestaurantQuickSaleProjection.company_id==device.company_id,RestaurantQuickSaleProjection.sale_global_id==sid))
            if source is None: raise RetryableDependencyError("Quick Sale credit source has not arrived")
            if source.branch_id!=device.branch_id or source.customer_global_id!=customer_gid or source.payment_method!="CREDIT": raise ValueError("Quick Sale allocation source conflicts")
            available=Decimal(str(source.net_total))-Decimal(str(session.scalar(select(func.coalesce(func.sum(RestaurantCustomerPaymentAllocationProjection.allocated_amount),0)).where(RestaurantCustomerPaymentAllocationProjection.company_id==device.company_id,RestaurantCustomerPaymentAllocationProjection.receivable_source_global_id==sid)) or 0))
        elif st=="DINE_IN_CUSTOMER_CREDIT":
            source=session.scalar(select(RestaurantDineInPaymentProjection).where(RestaurantDineInPaymentProjection.company_id==device.company_id,RestaurantDineInPaymentProjection.payment_global_id==sid))
            if source is None: raise RetryableDependencyError("Dine-In credit source has not arrived")
            if source.branch_id!=device.branch_id or source.payment_method!="CUSTOMER_CREDIT" or source.payload.get("customer_global_id")!=customer_gid: raise ValueError("Dine-In allocation source conflicts")
            available=Decimal(str(source.amount))-Decimal(str(session.scalar(select(func.coalesce(func.sum(RestaurantCustomerPaymentAllocationProjection.allocated_amount),0)).where(RestaurantCustomerPaymentAllocationProjection.company_id==device.company_id,RestaurantCustomerPaymentAllocationProjection.receivable_source_global_id==sid)) or 0))
        else: raise ValueError("Customer allocation source type is invalid")
        if value>available: raise ValueError("Customer allocation exceeds receivable balance")
        allocations.append((aid,st,sid,value)); total+=value
    if total+unallocated!=amount: raise ValueError("Customer Payment allocation total conflicts")
    existing=session.scalar(select(RestaurantCustomerPaymentProjection).where(RestaurantCustomerPaymentProjection.company_id==device.company_id,RestaurantCustomerPaymentProjection.customer_payment_global_id==gid))
    if existing:
        if existing.branch_id!=device.branch_id or existing.payload!=p: raise ValueError("Customer Payment immutable identity conflicts")
        return None
    session.add(RestaurantCustomerPaymentProjection(company_id=device.company_id,branch_id=device.branch_id,device_id=device.id,customer_payment_global_id=gid,customer_global_id=customer_gid,amount=amount,unallocated_amount=unallocated,recorded_at_utc=_quick_sale_timestamp(p["recorded_at_utc"],"Customer Payment timestamp"),payload=dict(p)))
    for aid,st,sid,value in allocations: session.add(RestaurantCustomerPaymentAllocationProjection(company_id=device.company_id,branch_id=device.branch_id,customer_payment_global_id=gid,allocation_global_id=aid,receivable_source_type=st,receivable_source_global_id=sid,allocated_amount=value))


def _upsert_restaurant_pos_session(session,event,_event_row,device,closed=False):
    p=event.payload; gid=_quick_sale_uuid(p.get("pos_session_global_id"),"POS Session identity")
    if str(event.entity_type)!="RESTAURANT_POS_SESSION" or str(event.entity_global_id)!=gid: raise ValueError("POS Session identity is invalid")
    existing=session.scalar(select(RestaurantPosSessionProjection).where(RestaurantPosSessionProjection.company_id==device.company_id,RestaurantPosSessionProjection.pos_session_global_id==gid))
    if not closed:
        required={"pos_session_global_id","opened_at_utc","opening_cash","owner_user_global_id"}
        if not isinstance(p,dict) or set(p)!=required: raise ValueError("POS Session open payload is invalid")
        if existing:
            if existing.payload!=p or existing.branch_id!=device.branch_id: raise ValueError("POS Session open conflicts")
            return None
        session.add(RestaurantPosSessionProjection(company_id=device.company_id,branch_id=device.branch_id,device_id=device.id,pos_session_global_id=gid,status="OPEN",opened_at_utc=_quick_sale_timestamp(p["opened_at_utc"],"Session open time"),closed_at_utc=None,opening_cash=_quick_sale_decimal(p["opening_cash"],"Opening cash",money=True),expected_cash=None,counted_cash=None,variance=None,payload=dict(p))); return None
    required={"pos_session_global_id","opened_at_utc","closed_at_utc","opening_cash","expected_cash","counted_cash","variance","owner_user_global_id","closed_by_user_global_id"}
    if not isinstance(p,dict) or set(p)!=required or existing is None: raise RetryableDependencyError("POS Session open has not arrived")
    if existing.branch_id!=device.branch_id: raise ValueError("POS Session branch conflicts")
    if existing.status=="CLOSED":
        if existing.payload!=p: raise ValueError("POS Session close conflicts")
        return None
    existing.status="CLOSED"; existing.closed_at_utc=_quick_sale_timestamp(p["closed_at_utc"],"Session close time"); existing.expected_cash=_quick_sale_decimal(p["expected_cash"],"Expected cash",money=True); existing.counted_cash=_quick_sale_decimal(p["counted_cash"],"Counted cash",money=True); existing.variance=_quick_sale_decimal(p["variance"],"Cash variance",money=True); existing.payload=dict(p)


def _upsert_restaurant_drawer_movement(session,event,_event_row,device):
    p=event.payload; required={"drawer_movement_global_id","pos_session_global_id","movement_kind","direction","amount","occurred_at_utc","source_global_id","reference","reason","recorded_by_user_global_id"}
    if str(event.entity_type)!="RESTAURANT_POS_DRAWER_MOVEMENT" or not isinstance(p,dict) or set(p)!=required: raise ValueError("Drawer payload does not match contract v1")
    gid=_quick_sale_uuid(p["drawer_movement_global_id"],"Drawer movement identity"); session_gid=_quick_sale_uuid(p["pos_session_global_id"],"Drawer session identity")
    if str(event.entity_global_id)!=gid: raise ValueError("Drawer movement entity identity is invalid")
    parent=session.scalar(select(RestaurantPosSessionProjection).where(RestaurantPosSessionProjection.company_id==device.company_id,RestaurantPosSessionProjection.pos_session_global_id==session_gid))
    if parent is None: raise RetryableDependencyError("POS Session has not arrived")
    kind=str(p["movement_kind"] or "").upper(); direction=str(p["direction"] or "").upper(); amount=_quick_sale_decimal(p["amount"],"Drawer amount",money=True,positive=True)
    if kind not in {"CASH_IN","CASH_OUT","DINE_IN_CASH_PAYMENT","DINE_IN_CASH_REVERSAL","DINE_IN_POST_SETTLEMENT_REFUND","QUICK_SALE_CASH","QUICK_SALE_CASH_REFUND","CUSTOMER_PAYMENT_CASH"} or direction not in {"IN","OUT"}: raise ValueError("Drawer movement values are invalid")
    source=p["source_global_id"]
    if kind=="CUSTOMER_PAYMENT_CASH":
        parent_fact=session.scalar(select(RestaurantCustomerPaymentProjection).where(RestaurantCustomerPaymentProjection.company_id==device.company_id,RestaurantCustomerPaymentProjection.customer_payment_global_id==source))
        if parent_fact is None: raise RetryableDependencyError("Customer Payment has not arrived")
        if parent_fact.amount!=amount or parent_fact.payload.get("payment_method")!="CASH": raise ValueError("Customer Payment drawer source conflicts")
    elif kind=="DINE_IN_CASH_PAYMENT":
        parent_fact=session.scalar(select(RestaurantDineInPaymentProjection).where(RestaurantDineInPaymentProjection.company_id==device.company_id,RestaurantDineInPaymentProjection.payment_global_id==source))
        if parent_fact is None: raise RetryableDependencyError("Dine-In payment has not arrived")
        if parent_fact.amount!=amount or parent_fact.payment_method!="CASH": raise ValueError("Dine-In drawer source conflicts")
    elif kind=="QUICK_SALE_CASH":
        parent_fact=session.scalar(select(RestaurantQuickSaleProjection).where(RestaurantQuickSaleProjection.company_id==device.company_id,RestaurantQuickSaleProjection.sale_global_id==source))
        if parent_fact is None: raise RetryableDependencyError("Quick Sale has not arrived")
        if parent_fact.net_total!=amount or parent_fact.payment_method!="CASH": raise ValueError("Quick Sale drawer source conflicts")
    elif kind=="DINE_IN_CASH_REVERSAL":
        parent_fact=session.scalar(select(RestaurantDineInPaymentReversalProjection).where(RestaurantDineInPaymentReversalProjection.company_id==device.company_id,RestaurantDineInPaymentReversalProjection.payment_reversal_global_id==source))
        if parent_fact is None: raise RetryableDependencyError("Dine-In payment reversal has not arrived")
        if parent_fact.amount!=amount or parent_fact.payment_method!="CASH": raise ValueError("Dine-In reversal drawer source conflicts")
    elif kind=="DINE_IN_POST_SETTLEMENT_REFUND":
        parent_fact=session.scalar(select(RestaurantDineInRefundProjection).where(RestaurantDineInRefundProjection.company_id==device.company_id,RestaurantDineInRefundProjection.refund_global_id==source))
        if parent_fact is None: raise RetryableDependencyError("Dine-In refund has not arrived")
        if parent_fact.amount!=amount or parent_fact.refund_method!="CASH" or direction!="OUT": raise ValueError("Dine-In refund drawer source conflicts")
    elif kind=="QUICK_SALE_CASH_REFUND":
        parent_fact=session.scalar(select(RestaurantQuickSaleRefundProjection).where(RestaurantQuickSaleRefundProjection.company_id==device.company_id,RestaurantQuickSaleRefundProjection.refund_global_id==source))
        if parent_fact is None: raise RetryableDependencyError("Quick Sale refund has not arrived")
        if parent_fact.amount!=amount or parent_fact.refund_method!="CASH": raise ValueError("Quick Sale refund drawer source conflicts")
    existing=session.scalar(select(RestaurantDrawerMovementProjection).where(RestaurantDrawerMovementProjection.company_id==device.company_id,RestaurantDrawerMovementProjection.drawer_movement_global_id==gid))
    if existing:
        if existing.branch_id!=device.branch_id or existing.payload!=p: raise ValueError("Drawer movement immutable identity conflicts")
        return None
    session.add(RestaurantDrawerMovementProjection(company_id=device.company_id,branch_id=device.branch_id,device_id=device.id,drawer_movement_global_id=gid,pos_session_global_id=session_gid,movement_kind=kind,direction=direction,amount=amount,occurred_at_utc=_quick_sale_timestamp(p["occurred_at_utc"],"Drawer timestamp"),source_global_id=p["source_global_id"],payload=dict(p)))


def apply_event(session, event, event_row, device):
    if event.event_type == "RESTAURANT_CUSTOMER_PAYMENT_RECORDED":
        return _upsert_restaurant_customer_payment(session, event, event_row, device)
    if event.event_type == "RESTAURANT_POS_SESSION_OPENED":
        return _upsert_restaurant_pos_session(session, event, event_row, device, closed=False)
    if event.event_type == "RESTAURANT_POS_SESSION_CLOSED":
        return _upsert_restaurant_pos_session(session, event, event_row, device, closed=True)
    if event.event_type == "RESTAURANT_POS_DRAWER_MOVEMENT_RECORDED":
        return _upsert_restaurant_drawer_movement(session, event, event_row, device)
    if event.event_type == "RESTAURANT_DINE_IN_REFUND_RECORDED":
        return _upsert_restaurant_dine_in_refund(session, event, event_row, device)
    if event.event_type == "RESTAURANT_DINE_IN_CORRECTED":
        return _upsert_restaurant_dine_in_correction(session, event, event_row, device)
    if event.event_type in _INVENTORY_EVENT_KINDS:
        return _upsert_restaurant_inventory_fact(session, event, event_row, device)
    if event.event_type == "RESTAURANT_PURCHASE_RECEIVED":
        return _upsert_restaurant_purchase_received(session, event, event_row, device)
    if event.event_type == "RESTAURANT_PURCHASE_CORRECTED":
        return _upsert_restaurant_purchase_correction(session, event, event_row, device)
    if event.event_type == "RESTAURANT_PURCHASE_CANCELLED":
        return _upsert_restaurant_purchase_cancellation(session, event, event_row, device)
    if event.event_type == "RESTAURANT_VENDOR_PAYMENT_RECORDED":
        return _upsert_restaurant_vendor_payment(session, event, event_row, device)
    if event.event_type == "RESTAURANT_TABLE_CONFIG_UPSERT":
        return _upsert_restaurant_table_config(session, event, event_row, device)
    if event.event_type == "RESTAURANT_FLOOR_CONFIG_UPSERT":
        return _upsert_restaurant_floor_config(session, event, event_row, device)
    if event.event_type == "RESTAURANT_CUSTOMER_PROFILE_UPSERT":
        return _upsert_restaurant_customer_profile(session, event, event_row, device)
    if event.event_type == "RESTAURANT_PRODUCT_PROFILE_UPSERT":
        return _upsert_restaurant_product_profile(session, event, event_row, device)
    if event.event_type == "RESTAURANT_UOM_CONFIG_UPSERT":
        return _upsert_restaurant_uom_config(session, event, event_row, device)
    if event.event_type == "RESTAURANT_UOM_CONVERSION_UPSERT":
        return _upsert_restaurant_uom_conversion(session, event, event_row, device)
    if event.event_type == "RESTAURANT_RECIPE_CONFIG_UPSERT":
        return _upsert_restaurant_recipe_config(session, event, event_row, device)
    if event.event_type == "RESTAURANT_WAREHOUSE_CONFIG_UPSERT":
        return _upsert_restaurant_warehouse_config(session, event, event_row, device)
    if event.event_type == "RESTAURANT_ITEM_TYPE_CONFIG_UPSERT":
        return _upsert_restaurant_item_type_config(session, event, event_row, device)
    if event.event_type == "RESTAURANT_PRODUCT_ITEM_TYPE_RELATION_UPSERT":
        return _upsert_restaurant_product_item_type_relation(session, event, event_row, device)
    if event.event_type == "RESTAURANT_VENDOR_PROFILE_UPSERT":
        return _upsert_restaurant_vendor_profile(session, event, event_row, device)
    if event.event_type == "RESTAURANT_EXPENSE_CREATED":
        return _upsert_restaurant_expense_created(session, event, event_row, device)
    if event.event_type == "RESTAURANT_EXPENSE_VOIDED":
        return _upsert_restaurant_expense_voided(session, event, event_row, device)
    if event.event_type == "RESTAURANT_EXPENSE_CORRECTED":
        return _upsert_restaurant_expense_corrected(session, event, event_row, device)
    if event.event_type == "RESTAURANT_QUICK_SALE_COMPLETED":
        return _upsert_restaurant_quick_sale_completed(session, event, event_row, device)
    if event.event_type == "RESTAURANT_QUICK_SALE_RETURNED":
        return _upsert_restaurant_quick_sale_returned(session, event, event_row, device)
    if event.event_type == "RESTAURANT_QUICK_SALE_VOIDED":
        return _upsert_restaurant_quick_sale_voided(session, event, event_row, device)
    if event.event_type == "RESTAURANT_QUICK_SALE_REFUND_RECORDED":
        return _upsert_restaurant_quick_sale_refund_recorded(session, event, event_row, device)
    if event.event_type == "RESTAURANT_QUICK_SALE_CORRECTED":
        return _upsert_restaurant_quick_sale_corrected(session, event, event_row, device)
    if event.event_type == "RESTAURANT_DINE_IN_PLACEMENT_COMMITTED":
        return _upsert_restaurant_dine_in_placement(session, event, event_row, device)
    if event.event_type == "RESTAURANT_DINE_IN_BILL_ISSUED":
        return _upsert_restaurant_dine_in_bill(session, event, event_row, device)
    if event.event_type == "RESTAURANT_DINE_IN_PAYMENT_RECORDED":
        return _upsert_restaurant_dine_in_payment(session, event, event_row, device)
    if event.event_type == "RESTAURANT_DINE_IN_PAYMENT_REVERSED":
        return _upsert_restaurant_dine_in_payment_reversal(session, event, event_row, device)
    if event.event_type == "RESTAURANT_DINE_IN_CANCELLATION_APPROVED":
        return _upsert_restaurant_dine_in_cancellation(session, event, event_row, device)
    if event.event_type == "RESTAURANT_DINE_IN_SETTLED":
        return _upsert_restaurant_dine_in_settlement(session, event, event_row, device)
    if event.event_type in MASTER_TYPES:
        _upsert_master(session, event, device)
    elif event.event_type in FINANCIAL_TYPES:
        _upsert_financial(session, event, event_row, device)
    else:
        raise ValueError("Unsupported event type")
