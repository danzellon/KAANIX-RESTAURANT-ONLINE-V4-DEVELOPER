"""Shared Cloud-side Phase 9C Restaurant capability contract (no projections)."""

from datetime import datetime, timezone


PROTOCOL_NAME = "KAANIX_RESTAURANT_SYNC"
PROTOCOL_VERSION = 1
CAPABILITY_CONTRACT_VERSION = 1
SUPPORTED_SCHEMA_VERSIONS = (22,)
SUPPORTED_EVENT_VERSIONS = {
    "RESTAURANT_TABLE_CONFIG_UPSERT": [1],
    "RESTAURANT_FLOOR_CONFIG_UPSERT": [1],
    "RESTAURANT_CUSTOMER_PROFILE_UPSERT": [1],
    "RESTAURANT_PRODUCT_PROFILE_UPSERT": [1],
    "RESTAURANT_UOM_CONFIG_UPSERT": [1],
    "RESTAURANT_UOM_CONVERSION_UPSERT": [1],
    "RESTAURANT_RECIPE_CONFIG_UPSERT": [1],
    "RESTAURANT_WAREHOUSE_CONFIG_UPSERT": [1],
    "RESTAURANT_ITEM_TYPE_CONFIG_UPSERT": [1],
    "RESTAURANT_PRODUCT_ITEM_TYPE_RELATION_UPSERT": [1],
    "RESTAURANT_VENDOR_PROFILE_UPSERT": [1],
    "RESTAURANT_EXPENSE_CREATED": [1],
    "RESTAURANT_EXPENSE_VOIDED": [1],
    "RESTAURANT_EXPENSE_CORRECTED": [1],
    "RESTAURANT_QUICK_SALE_COMPLETED": [1],
    "RESTAURANT_QUICK_SALE_RETURNED": [1],
    "RESTAURANT_QUICK_SALE_VOIDED": [1],
    "RESTAURANT_QUICK_SALE_REFUND_RECORDED": [1],
    "RESTAURANT_QUICK_SALE_CORRECTED": [1],
    "RESTAURANT_DINE_IN_PLACEMENT_COMMITTED": [1],
    "RESTAURANT_DINE_IN_BILL_ISSUED": [1],
    "RESTAURANT_DINE_IN_PAYMENT_RECORDED": [1],
    "RESTAURANT_DINE_IN_PAYMENT_REVERSED": [1],
    "RESTAURANT_DINE_IN_CANCELLATION_APPROVED": [1],
    "RESTAURANT_DINE_IN_SETTLED": [1],
    "RESTAURANT_DINE_IN_REFUND_RECORDED": [1],
    "RESTAURANT_DINE_IN_CORRECTED": [1],
    "RESTAURANT_INVENTORY_ADJUSTMENT_COMMITTED": [1],
    "RESTAURANT_INVENTORY_TRANSFER_COMMITTED": [1],
    "RESTAURANT_INVENTORY_DAMAGE_RECORDED": [1],
    "RESTAURANT_INVENTORY_COUNT_RECONCILED": [1],
    "RESTAURANT_KITCHEN_PRODUCTION_COMMITTED": [1],
    "RESTAURANT_KITCHEN_WASTAGE_RECORDED": [1],
    "RESTAURANT_PURCHASE_RECEIVED": [1],
    "RESTAURANT_PURCHASE_CORRECTED": [1],
    "RESTAURANT_PURCHASE_CANCELLED": [1],
    "RESTAURANT_VENDOR_PAYMENT_RECORDED": [1],
    "RESTAURANT_CUSTOMER_PAYMENT_RECORDED": [1],
    "RESTAURANT_POS_SESSION_OPENED": [1],
    "RESTAURANT_POS_SESSION_CLOSED": [1],
    "RESTAURANT_POS_DRAWER_MOVEMENT_RECORDED": [1],
}


def capability_manifest(protocol_name, protocol_version, schema_version):
    """Return a machine-readable, secret-free, fail-closed manifest."""
    try:
        protocol_version = int(protocol_version or 0)
    except (TypeError, ValueError):
        protocol_version = 0
    try:
        schema_version = int(schema_version or 0)
    except (TypeError, ValueError):
        schema_version = 0
    compatible = (str(protocol_name or "") == PROTOCOL_NAME and
                  protocol_version == PROTOCOL_VERSION and schema_version in SUPPORTED_SCHEMA_VERSIONS)
    if compatible:
        reason = "Restaurant configuration metadata and approved immutable reporting facts upload enabled"
    elif str(protocol_name or "") != PROTOCOL_NAME:
        reason = "Unsupported Restaurant protocol name"
    elif protocol_version != PROTOCOL_VERSION:
        reason = "Unsupported Restaurant protocol version"
    else:
        reason = "Unsupported Restaurant schema version"
    return {
        "protocol": {"name": PROTOCOL_NAME, "version": PROTOCOL_VERSION,
                     "supported_versions": [PROTOCOL_VERSION],
                     "capability_contract_version": CAPABILITY_CONTRACT_VERSION},
        "supported_schema_versions": list(SUPPORTED_SCHEMA_VERSIONS),
        "supported_event_versions": dict(SUPPORTED_EVENT_VERSIONS),
        "compatible": compatible,
        # This is deliberately a family-level allow-list, not a broad
        # Restaurant operational-sync switch. Download remains disabled.
        "upload_allowed": compatible,
        "upload_event_types": list(SUPPORTED_EVENT_VERSIONS),
        "download_allowed": False,
        "reason": ("Restaurant configuration metadata, approved immutable facts, Step 1 inventory evidence, and Step 2 Purchase/Payable evidence upload enabled; unsupported operational event families remain disabled"
                   if compatible else reason),
        "server": {"compatibility": "COMPATIBLE" if compatible else "INCOMPATIBLE",
                   "time_utc": datetime.now(timezone.utc).isoformat()},
    }
