from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

PK = BigInteger().with_variant(Integer, "sqlite")
JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


def now_utc():
    return datetime.now(timezone.utc)


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    global_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class Branch(Base):
    __tablename__ = "branches"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    city: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "global_id"),)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    global_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    secret_hash: Mapped[str] = mapped_column(Text, nullable=False)
    generation: Mapped[str] = mapped_column(String(36), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_sequence: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)


class ReceivedEvent(Base):
    __tablename__ = "received_events"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    event_version: Mapped[int] = mapped_column(Integer, nullable=False)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False)
    device_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    processing_status: Mapped[str] = mapped_column(String(30), nullable=False)
    processing_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sequence_gap: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (UniqueConstraint("device_id", "device_sequence"),)


class RestaurantTableConfigProjection(Base):
    """Normalized, branch-scoped Restaurant table configuration mirror."""
    __tablename__ = "restaurant_table_config_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    table_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    floor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    table_code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    seats: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "table_global_id"),
        Index("ix_restaurant_table_config_scope", "company_id", "branch_id", "is_active", "table_code"),
    )


class RestaurantTableConfigConflict(Base):
    """Durable review record for rejected stale/equal table configuration revisions."""
    __tablename__ = "restaurant_table_config_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    table_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (Index("ix_restaurant_table_config_conflicts_scope", "company_id", "branch_id", "table_global_id", "id"),)


class RestaurantFloorConfigProjection(Base):
    __tablename__ = "restaurant_floor_config_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    floor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (UniqueConstraint("company_id", "floor_global_id"), Index("ix_restaurant_floor_config_scope", "company_id", "branch_id", "is_active", "sort_order"))


class RestaurantFloorConfigConflict(Base):
    __tablename__ = "restaurant_floor_config_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    floor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (Index("ix_restaurant_floor_config_conflicts_scope", "company_id", "branch_id", "floor_global_id", "id"),)


class RestaurantCustomerProfileProjection(Base):
    __tablename__ = "restaurant_customer_profile_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    customer_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    email: Mapped[str] = mapped_column(String(320), nullable=False, default="")
    address: Mapped[str] = mapped_column(String(5000), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "customer_global_id"),
        Index("ix_restaurant_customer_profile_scope", "company_id", "branch_id", "is_active", "name"),
    )


class RestaurantCustomerProfileConflict(Base):
    __tablename__ = "restaurant_customer_profile_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    customer_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_customer_profile_conflicts_scope", "company_id", "branch_id", "customer_global_id", "id"),
    )


class RestaurantProductProfileProjection(Base):
    __tablename__ = "restaurant_product_profile_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    sku: Mapped[str] = mapped_column(String(250), nullable=False, default="")
    barcode: Mapped[str] = mapped_column(String(250), nullable=False, default="")
    barcode_type: Mapped[str] = mapped_column(String(40), nullable=False, default="CODE128")
    category: Mapped[str] = mapped_column(String(250), nullable=False, default="")
    selling_price: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    is_menu_item: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_kitchen_item: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    menu_display_name: Mapped[str] = mapped_column(String(250), nullable=False, default="")
    menu_sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    inventory_mode: Mapped[str] = mapped_column(String(40), nullable=False, default="STANDARD")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "product_global_id"),
        Index("ix_restaurant_product_profile_scope", "company_id", "branch_id", "is_active", "category", "name"),
    )


class RestaurantProductProfileConflict(Base):
    __tablename__ = "restaurant_product_profile_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_product_profile_conflicts_scope", "company_id", "branch_id", "product_global_id", "id"),
    )


class RestaurantUomConfigProjection(Base):
    """Normalized UOM definition mirror; it is never a conversion or stock ledger."""
    __tablename__ = "restaurant_uom_config_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    uom_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    dimension: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "uom_global_id"),
        Index("ix_restaurant_uom_config_scope", "company_id", "branch_id", "is_active", "dimension", "code"),
    )


class RestaurantUomConfigConflict(Base):
    __tablename__ = "restaurant_uom_config_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    uom_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_uom_config_conflicts_scope", "company_id", "branch_id", "uom_global_id", "id"),
    )


class RestaurantUomConversionProjection(Base):
    """Normalized UOM relationship mirror; this never applies a conversion locally."""
    __tablename__ = "restaurant_uom_conversion_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    conversion_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    from_uom_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    to_uom_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    factor: Mapped[str] = mapped_column(String(64), nullable=False)
    product_global_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "conversion_global_id"),
        Index("ix_restaurant_uom_conversion_scope", "company_id", "branch_id", "is_active", "from_uom_global_id", "to_uom_global_id"),
    )


class RestaurantUomConversionConflict(Base):
    __tablename__ = "restaurant_uom_conversion_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    conversion_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_uom_conversion_conflicts_scope", "company_id", "branch_id", "conversion_global_id", "id"),
    )


class RestaurantRecipeConfigProjection(Base):
    """Current Recipe/BOM configuration aggregate; never production or cost history."""
    __tablename__ = "restaurant_recipe_config_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    recipe_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    finished_product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    yield_quantity: Mapped[str] = mapped_column(String(64), nullable=False)
    yield_uom_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    mode: Mapped[str] = mapped_column(String(40), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "recipe_global_id"),
        Index("ix_restaurant_recipe_config_scope", "company_id", "branch_id", "is_active", "finished_product_global_id"),
    )


class RestaurantRecipeConfigIngredientProjection(Base):
    """Ordered ingredient rows owned by a projected Recipe/BOM aggregate."""
    __tablename__ = "restaurant_recipe_config_ingredient_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    recipe_projection_id: Mapped[int] = mapped_column(ForeignKey("restaurant_recipe_config_projections.id"), nullable=False, index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity: Mapped[str] = mapped_column(String(64), nullable=False)
    uom_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    __table_args__ = (UniqueConstraint("recipe_projection_id", "sequence"),)


class RestaurantRecipeConfigConflict(Base):
    __tablename__ = "restaurant_recipe_config_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    recipe_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_recipe_config_conflicts_scope", "company_id", "branch_id", "recipe_global_id", "id"),
    )


class RestaurantWarehouseConfigProjection(Base):
    """Warehouse master metadata only; it is never an inventory balance projection."""
    __tablename__ = "restaurant_warehouse_config_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "warehouse_global_id"),
        Index("ix_restaurant_warehouse_config_scope", "company_id", "branch_id", "is_active", "code"),
    )


class RestaurantWarehouseConfigConflict(Base):
    __tablename__ = "restaurant_warehouse_config_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_warehouse_config_conflicts_scope", "company_id", "branch_id", "warehouse_global_id", "id"),
    )


class RestaurantItemTypeConfigProjection(Base):
    """Item Type master metadata only; products and inventory remain local-only."""
    __tablename__ = "restaurant_item_type_config_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    item_type_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "item_type_global_id"),
        Index("ix_restaurant_item_type_config_scope", "company_id", "branch_id", "is_active", "name"),
    )


class RestaurantItemTypeConfigConflict(Base):
    __tablename__ = "restaurant_item_type_config_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    item_type_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_item_type_config_conflicts_scope", "company_id", "branch_id", "item_type_global_id", "id"),
    )


class RestaurantProductItemTypeRelationProjection(Base):
    """Current Product-to-Item-Type link; never a Product or inventory projection."""
    __tablename__ = "restaurant_product_item_type_relation_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    item_type_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "product_global_id"),
        Index("ix_restaurant_product_item_type_relation_scope", "company_id", "branch_id", "item_type_global_id"),
    )


class RestaurantProductItemTypeRelationConflict(Base):
    __tablename__ = "restaurant_product_item_type_relation_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_product_item_type_relation_conflicts_scope", "company_id", "branch_id", "product_global_id", "id"),
    )


class RestaurantVendorProfileProjection(Base):
    """Vendor master metadata only; payables, purchases and stock remain local-only."""
    __tablename__ = "restaurant_vendor_profile_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    vendor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    address: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "vendor_global_id"),
        Index("ix_restaurant_vendor_profile_scope", "company_id", "branch_id", "is_active", "name"),
    )


class RestaurantVendorProfileConflict(Base):
    __tablename__ = "restaurant_vendor_profile_conflicts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    vendor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    received_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision_updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_vendor_profile_conflicts_scope", "company_id", "branch_id", "vendor_global_id", "id"),
    )


class RestaurantExpenseProjection(Base):
    """Current reporting view backed by immutable Restaurant Expense facts.

    This intentionally is not ``FinancialProjection``: accepting a local
    Expense fact must not execute a Cloud accounting, drawer, stock, or party
    side effect.
    """
    __tablename__ = "restaurant_expense_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    expense_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    category: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False)
    expense_date: Mapped[str] = mapped_column(String(32), nullable=False)
    source_created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    corrects_expense_global_id: Mapped[str | None] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    voided_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    replacement_expense_global_id: Mapped[str | None] = mapped_column(String(36))
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "expense_global_id"),
        Index("ix_restaurant_expense_projection_scope", "company_id", "branch_id", "status", "expense_date"),
    )


class RestaurantExpenseFact(Base):
    """Immutable accepted lifecycle fact for audit/history/report reconstruction."""
    __tablename__ = "restaurant_expense_facts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    expense_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    fact_type: Mapped[str] = mapped_column(String(40), nullable=False)
    related_expense_global_id: Mapped[str | None] = mapped_column(String(36))
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        Index("ix_restaurant_expense_fact_scope", "company_id", "branch_id", "expense_global_id", "id"),
    )


class RestaurantQuickSaleProjection(Base):
    """Immutable Quick Sale reporting projection; it never executes a sale locally or in Cloud."""
    __tablename__ = "restaurant_quick_sale_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(100), nullable=False)
    customer_global_id: Mapped[str | None] = mapped_column(String(36))
    payment_method: Mapped[str] = mapped_column(String(20), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    discount_type: Mapped[str] = mapped_column(String(20), nullable=False)
    discount_value: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    net_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    completed_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (
        UniqueConstraint("company_id", "sale_global_id"),
        Index("ix_restaurant_quick_sale_scope", "company_id", "branch_id", "completed_at_utc", "payment_method"),
    )


class RestaurantQuickSaleLineProjection(Base):
    __tablename__ = "restaurant_quick_sale_line_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    sale_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    line_discount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    inventory_mode_at_sale: Mapped[str] = mapped_column(String(20), nullable=False)
    __table_args__ = (
        UniqueConstraint("company_id", "sale_line_global_id"),
        Index("ix_restaurant_quick_sale_line_scope", "company_id", "branch_id", "sale_global_id", "product_global_id"),
    )


class RestaurantQuickSaleInventoryEffectProjection(Base):
    """Cloud reporting projection of an embedded local Sale effect, never a stock command."""
    __tablename__ = "restaurant_quick_sale_inventory_effect_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    effect_key: Mapped[str] = mapped_column(String(160), nullable=False)
    source_sale_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effect_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    recipe_global_id: Mapped[str | None] = mapped_column(String(36))
    recipe_version_number: Mapped[int | None] = mapped_column(Integer)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (
        UniqueConstraint("event_id", "effect_key"),
        Index("ix_restaurant_quick_sale_effect_scope", "company_id", "branch_id", "product_global_id", "occurred_at_utc"),
    )


class RestaurantQuickSaleReturnProjection(Base):
    """Immutable reporting projection of a locally completed Standard/Batch return."""
    __tablename__ = "restaurant_quick_sale_return_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    return_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    returned_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    __table_args__ = (
        UniqueConstraint("company_id", "return_global_id"),
        Index("ix_restaurant_quick_sale_return_scope", "company_id", "branch_id", "original_sale_global_id", "returned_at_utc"),
    )


class RestaurantQuickSaleReturnLineProjection(Base):
    __tablename__ = "restaurant_quick_sale_return_line_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    return_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_sale_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    return_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    inventory_mode_at_sale: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    data: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (
        UniqueConstraint("company_id", "return_global_id", "original_sale_line_global_id"),
        Index("ix_restaurant_quick_sale_return_line_scope", "company_id", "branch_id", "original_sale_global_id", "original_sale_line_global_id"),
    )


class RestaurantQuickSaleReturnInventoryEffectProjection(Base):
    """A reported local stock effect; it never mutates a Cloud stock balance."""
    __tablename__ = "restaurant_quick_sale_return_inventory_effect_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    return_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    effect_key: Mapped[str] = mapped_column(String(160), nullable=False)
    source_sale_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effect_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (
        UniqueConstraint("event_id", "effect_key"),
        Index("ix_restaurant_quick_sale_return_effect_scope", "company_id", "branch_id", "product_global_id", "occurred_at_utc"),
    )


class RestaurantQuickSaleVoidProjection(Base):
    """Immutable reporting projection of a locally committed Quick Sale void."""
    __tablename__ = "restaurant_quick_sale_void_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    void_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    voided_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    __table_args__ = (
        UniqueConstraint("company_id", "void_global_id"),
        UniqueConstraint("company_id", "original_sale_global_id"),
        Index("ix_restaurant_quick_sale_void_scope", "company_id", "branch_id", "original_sale_global_id", "voided_at_utc"),
    )


class RestaurantQuickSaleVoidInventoryEffectProjection(Base):
    """Reported local void effect only; it never changes Cloud inventory."""
    __tablename__ = "restaurant_quick_sale_void_inventory_effect_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    void_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    effect_key: Mapped[str] = mapped_column(String(160), nullable=False)
    source_sale_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effect_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    inventory_mode_at_sale: Mapped[str] = mapped_column(String(20), nullable=False)
    recipe_global_id: Mapped[str | None] = mapped_column(String(36))
    recipe_version_number: Mapped[int | None] = mapped_column(Integer)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (
        UniqueConstraint("event_id", "effect_key"),
        Index("ix_restaurant_quick_sale_void_effect_scope", "company_id", "branch_id", "product_global_id", "occurred_at_utc"),
    )


class RestaurantQuickSaleRefundProjection(Base):
    __tablename__ = "restaurant_quick_sale_refund_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    refund_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    related_return_global_id: Mapped[str | None] = mapped_column(String(36))
    related_void_global_id: Mapped[str | None] = mapped_column(String(36))
    refund_method: Mapped[str] = mapped_column(String(12), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    refunded_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "refund_global_id"),)


class RestaurantQuickSaleRefundDrawerEffectProjection(Base):
    """Reporting evidence of one locally committed Cash refund drawer OUT.

    This is intentionally not a Cloud drawer command and has no relationship to
    a Cloud POS-session balance.  It exists solely so reporting can reconcile
    the immutable local refund evidence without replaying a cash movement.
    """
    __tablename__ = "restaurant_quick_sale_refund_drawer_effect_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    refund_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    effect_key: Mapped[str] = mapped_column(String(160), nullable=False)
    session_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (
        UniqueConstraint("event_id", "effect_key"),
        UniqueConstraint("company_id", "effect_key"),
        Index("ix_restaurant_quick_sale_refund_drawer_scope", "company_id", "branch_id", "refund_global_id"),
    )


class RestaurantQuickSaleCorrectionProjection(Base):
    """Reporting-only immutable link between a voided Sale and its replacement."""
    __tablename__ = "restaurant_quick_sale_correction_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    correction_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    replacement_sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    corrected_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    original_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    replacement_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    settlement_difference: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    __table_args__ = (
        UniqueConstraint("company_id", "correction_global_id"),
        UniqueConstraint("company_id", "original_sale_global_id"),
        UniqueConstraint("company_id", "replacement_sale_global_id"),
        Index("ix_restaurant_quick_sale_correction_scope", "company_id", "branch_id", "original_sale_global_id", "corrected_at_utc"),
    )


class RestaurantDineInOrderProjection(Base):
    """Minimal grouping projection created by the first immutable placement."""
    __tablename__ = "restaurant_dine_in_order_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    order_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    floor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    table_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    first_placement_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "order_global_id"),)


class RestaurantDineInPlacementProjection(Base):
    """Reporting-only immutable local placement fact; never a Cloud order engine."""
    __tablename__ = "restaurant_dine_in_placement_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    placement_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    order_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    floor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    table_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    committed_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    __table_args__ = (
        UniqueConstraint("company_id", "placement_global_id"),
        UniqueConstraint("company_id", "order_global_id", "revision"),
        Index("ix_restaurant_dine_in_placement_scope", "company_id", "branch_id", "order_global_id", "committed_at_utc"),
    )


class RestaurantDineInPlacementLineProjection(Base):
    __tablename__ = "restaurant_dine_in_placement_line_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    placement_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    order_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity_placed: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    inventory_mode_at_placement: Mapped[str] = mapped_column(String(20), nullable=False)
    data: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (
        UniqueConstraint("company_id", "placement_global_id", "order_line_global_id"),
        Index("ix_restaurant_dine_in_placement_line_scope", "company_id", "branch_id", "placement_global_id"),
    )


class RestaurantDineInPlacementInventoryEffectProjection(Base):
    """Immutable reported local inventory effect; it never changes Cloud/local stock."""
    __tablename__ = "restaurant_dine_in_placement_inventory_effect_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    placement_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    effect_key: Mapped[str] = mapped_column(String(160), nullable=False)
    source_order_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effect_kind: Mapped[str] = mapped_column(String(60), nullable=False)
    inventory_mode_at_placement: Mapped[str] = mapped_column(String(20), nullable=False)
    recipe_global_id: Mapped[str | None] = mapped_column(String(36))
    recipe_version_global_id: Mapped[str | None] = mapped_column(String(36))
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (
        UniqueConstraint("company_id", "effect_key"),
        Index("ix_restaurant_dine_in_placement_effect_scope", "company_id", "branch_id", "product_global_id", "occurred_at_utc"),
    )


class RestaurantDineInBillProjection(Base):
    """Immutable commercial Dine-In bill evidence; never executes payment or stock."""
    __tablename__ = "restaurant_dine_in_bill_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    bill_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    order_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    customer_global_id: Mapped[str | None] = mapped_column(String(36))
    bill_number: Mapped[str] = mapped_column(String(120), nullable=False)
    issued_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "bill_global_id"),)


class RestaurantDineInBillLineProjection(Base):
    __tablename__ = "restaurant_dine_in_bill_line_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    bill_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    bill_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    data: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "bill_line_global_id"),)


class RestaurantDineInPaymentProjection(Base):
    __tablename__ = "restaurant_dine_in_payment_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    payment_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    bill_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    order_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    paid_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "payment_global_id"),)


class RestaurantDineInPaymentReversalProjection(Base):
    __tablename__ = "restaurant_dine_in_payment_reversal_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    payment_reversal_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payment_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    bill_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    order_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    reversed_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "payment_reversal_global_id"),)


class RestaurantDineInCancellationProjection(Base):
    """Reporting-only immutable approved cancellation; never performs stock work."""
    __tablename__ = "restaurant_dine_in_cancellation_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    cancellation_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    order_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_order_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_placement_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    inventory_mode_at_placement: Mapped[str] = mapped_column(String(20), nullable=False)
    disposition: Mapped[str] = mapped_column(String(30), nullable=False)
    preparation_state_at_approval: Mapped[str] = mapped_column(String(20), nullable=False)
    approved_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "cancellation_global_id"),)


class RestaurantDineInCancellationInventoryEffectProjection(Base):
    """Explicit reported correction only; it is not an inventory command."""
    __tablename__ = "restaurant_dine_in_cancellation_inventory_effect_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    cancellation_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    effect_key: Mapped[str] = mapped_column(String(160), nullable=False)
    source_placement_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_order_line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    inventory_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "effect_key"),)


class RestaurantDineInSettlementProjection(Base):
    """Reporting-only operational close fact; never releases a local table."""
    __tablename__ = "restaurant_dine_in_settlement_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    settlement_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    order_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    bill_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    floor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    table_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    settled_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    kitchen_override_used: Mapped[bool] = mapped_column(Boolean, nullable=False)
    kitchen_override_reason: Mapped[str | None] = mapped_column(Text)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "settlement_global_id"),)


class RestaurantDineInRefundProjection(Base):
    """Immutable post-settlement money return; never a Cloud command."""
    __tablename__ = "restaurant_dine_in_refund_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    refund_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    order_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    bill_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payment_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    split_global_id: Mapped[str | None] = mapped_column(String(36))
    customer_global_id: Mapped[str | None] = mapped_column(String(36))
    pos_session_global_id: Mapped[str | None] = mapped_column(String(36))
    refund_method: Mapped[str] = mapped_column(String(24), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    refunded_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "refund_global_id"),)


class RestaurantDineInCorrectionProjection(Base):
    """Immutable commercial correction relationship, separate from cash custody."""
    __tablename__ = "restaurant_dine_in_correction_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    correction_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    order_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    bill_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    corrected_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    settlement_difference: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    corrected_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "correction_global_id"),)


class RestaurantInventoryOperationProjection(Base):
    """Immutable reporting header for Step 1 stock evidence; never a stock command."""
    __tablename__ = "restaurant_inventory_operation_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    operation_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    operation_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    event_type: Mapped[str] = mapped_column(String(90), nullable=False)
    reference: Mapped[str] = mapped_column(String(160), nullable=False)
    committed_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "operation_global_id"),
        Index("ix_restaurant_inventory_operation_scope", "company_id", "branch_id", "operation_kind", "committed_at_utc"))


class RestaurantInventoryEffectProjection(Base):
    """One explicit signed reporting effect, uniquely keyed per tenant."""
    __tablename__ = "restaurant_inventory_effect_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    operation_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    effect_key: Mapped[str] = mapped_column(String(160), nullable=False)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effect_kind: Mapped[str] = mapped_column(String(60), nullable=False)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "effect_key"),
        Index("ix_restaurant_inventory_effect_scope", "company_id", "branch_id", "warehouse_global_id", "product_global_id", "occurred_at_utc"))


class RestaurantPurchaseProjection(Base):
    __tablename__ = "restaurant_purchase_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    purchase_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    vendor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    purchase_number: Mapped[str] = mapped_column(String(120), nullable=False)
    committed_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "purchase_global_id"),)


class RestaurantPurchaseFactProjection(Base):
    """Correction/cancellation history; original purchases are never overwritten."""
    __tablename__ = "restaurant_purchase_fact_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    fact_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    purchase_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    fact_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    committed_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "fact_global_id"),)


class RestaurantPurchaseInventoryEffectProjection(Base):
    __tablename__ = "restaurant_purchase_inventory_effect_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    fact_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    effect_key: Mapped[str] = mapped_column(String(160), nullable=False)
    purchase_line_global_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    warehouse_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effect_kind: Mapped[str] = mapped_column(String(60), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "effect_key"),)


class RestaurantPurchasePayableEffectProjection(Base):
    __tablename__ = "restaurant_purchase_payable_effect_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    fact_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    purchase_global_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    effect_key: Mapped[str] = mapped_column(String(160), nullable=False)
    vendor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    amount_delta: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    effect_kind: Mapped[str] = mapped_column(String(60), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "effect_key"),)


class RestaurantVendorPaymentProjection(Base):
    __tablename__ = "restaurant_vendor_payment_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), nullable=False, index=True)
    vendor_payment_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    vendor_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18,2), nullable=False)
    unallocated_amount: Mapped[Decimal] = mapped_column(Numeric(18,2), nullable=False)
    recorded_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "vendor_payment_global_id"),)


class RestaurantVendorPaymentAllocationProjection(Base):
    __tablename__ = "restaurant_vendor_payment_allocation_projections"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    vendor_payment_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    allocation_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    purchase_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(18,2), nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "allocation_global_id"),)


class MasterProjection(Base):
    __tablename__ = "master_entities"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(250), default="", nullable=False)
    attributes: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (UniqueConstraint("company_id", "entity_type", "global_id"),
        Index("ix_master_report_scope","company_id","entity_type","branch_id","is_active","global_id"))


class FinancialProjection(Base):
    __tablename__ = "financial_entities"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    document_number: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    projection: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (UniqueConstraint("company_id", "entity_type", "global_id"),
        Index("ix_financial_report_scope","company_id","branch_id","entity_type","updated_at_utc","id"))


class FinancialLine(Base):
    __tablename__ = "financial_lines"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    parent_type: Mapped[str] = mapped_column(String(40), nullable=False)
    parent_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    line_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str | None] = mapped_column(String(36))
    quantity: Mapped[float] = mapped_column(Numeric(18, 4), default=0, nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    data: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "parent_type", "line_global_id"),
        Index("ix_financial_lines_parent_report","company_id","parent_type","parent_global_id","product_global_id"))


class CloudPaymentAllocation(Base):
    """Immutable payment breakdown for newly-created connected transactions."""
    __tablename__="cloud_payment_allocations"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    source_type: Mapped[str]=mapped_column(String(30),nullable=False)
    source_global_id: Mapped[str]=mapped_column(String(36),nullable=False)
    allocation_number: Mapped[int]=mapped_column(Integer,nullable=False)
    method_code: Mapped[str]=mapped_column(String(30),nullable=False)
    method_name: Mapped[str]=mapped_column(String(80),nullable=False)
    category: Mapped[str]=mapped_column(String(20),nullable=False)
    amount: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    reference: Mapped[str]=mapped_column(String(120),nullable=False,default="")
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","source_type","source_global_id","allocation_number"),
        Index("ix_payment_allocation_report","company_id","branch_id","method_code","created_at_utc"))


class StockMovement(Base):
    __tablename__ = "stock_movements"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    # NULL retains the historical branch-level/default-warehouse meaning.  New
    # connected Restaurant operations always record an explicit warehouse.
    warehouse_global_id: Mapped[str | None] = mapped_column(String(36), index=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    movement_type: Mapped[str] = mapped_column(String(40), nullable=False)
    quantity_delta: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    __table_args__ = (UniqueConstraint("event_id", "product_global_id", "movement_type"),
        Index("ix_stock_report_scope","company_id","branch_id","product_global_id","movement_type","occurred_at_utc"))


class CloudUser(Base):
    __tablename__ = "cloud_users"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    mobile_number: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    all_branches: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    password_changed_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    theme_mode: Mapped[str] = mapped_column(String(10), default="light", nullable=False)
    theme_accent: Mapped[str] = mapped_column(String(12), default="purple", nullable=False)
    language: Mapped[str] = mapped_column(String(5), default="en", nullable=False)
    permission_preset: Mapped[str] = mapped_column(String(20), default="ROLE_DEFAULT", nullable=False)
    permission_overrides: Mapped[dict] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    last_login_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_logout_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CompanySettings(Base):
    __tablename__="company_settings"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,unique=True,index=True)
    business: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False,default=dict)
    pos: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False,default=dict)
    receipt: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False,default=dict)
    inventory: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False,default=dict)
    credit: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False,default=dict)
    purchase: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False,default=dict)
    updated_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
    updated_by_user_id: Mapped[int|None]=mapped_column(ForeignKey("cloud_users.id"))


class CloudTerminal(Base):
    __tablename__="cloud_terminals"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    terminal_uuid: Mapped[str]=mapped_column(String(36),nullable=False)
    name: Mapped[str]=mapped_column(String(160),default="Browser POS",nullable=False)
    assigned_user_id: Mapped[int|None]=mapped_column(ForeignKey("cloud_users.id"),index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    is_active: Mapped[bool]=mapped_column(Boolean,default=True,nullable=False,index=True)
    last_seen_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    last_sync_at_utc: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","terminal_uuid"),)


class DocumentSequence(Base):
    """Tenant/branch-scoped monotonic display number; UUID identities remain authoritative."""
    __tablename__="document_sequences"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    document_type: Mapped[str]=mapped_column(String(40),nullable=False)
    last_value: Mapped[int]=mapped_column(BigInteger,nullable=False,default=0)
    __table_args__=(UniqueConstraint("company_id","branch_id","document_type"),)


class SecurityAudit(Base):
    __tablename__="security_audit"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int|None]=mapped_column(ForeignKey("branches.id"),index=True)
    user_id: Mapped[int|None]=mapped_column(ForeignKey("cloud_users.id"),index=True)
    username: Mapped[str]=mapped_column(String(160),default="",nullable=False)
    action: Mapped[str]=mapped_column(String(60),nullable=False,index=True)
    module: Mapped[str]=mapped_column(String(40),nullable=False,index=True)
    entity_type: Mapped[str]=mapped_column(String(40),default="",nullable=False)
    entity_reference: Mapped[str]=mapped_column(String(120),default="",nullable=False,index=True)
    details: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False,default=dict)
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc,index=True)
    __table_args__=(Index("ix_security_audit_scope_date","company_id","created_at_utc","id"),)


class ReturnDocument(Base):
    """Immutable compensating document for a posted sale or purchase."""
    __tablename__="return_documents"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    return_type: Mapped[str]=mapped_column(String(20),nullable=False,index=True)
    global_id: Mapped[str]=mapped_column(String(36),nullable=False,unique=True)
    return_number: Mapped[str]=mapped_column(String(100),nullable=False)
    original_global_id: Mapped[str]=mapped_column(String(36),nullable=False,index=True)
    party_global_id: Mapped[str|None]=mapped_column(String(36),index=True)
    reason: Mapped[str]=mapped_column(Text,nullable=False)
    total_amount: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    idempotency_key: Mapped[str]=mapped_column(String(100),nullable=False)
    created_by_user_id: Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False,index=True)
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","return_number"),UniqueConstraint("company_id","idempotency_key"),Index("ix_returns_original","company_id","return_type","original_global_id"))


class ReturnLine(Base):
    __tablename__="return_lines"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    return_id: Mapped[int]=mapped_column(ForeignKey("return_documents.id",ondelete="CASCADE"),nullable=False,index=True)
    original_line_id: Mapped[int]=mapped_column(BigInteger,nullable=False,index=True)
    product_global_id: Mapped[str]=mapped_column(String(36),nullable=False,index=True)
    product_name: Mapped[str]=mapped_column(String(250),nullable=False)
    quantity: Mapped[float]=mapped_column(Numeric(18,4),nullable=False)
    unit_amount: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    line_amount: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    __table_args__=(UniqueConstraint("return_id","original_line_id"),)


class MigrationImport(Base):
    """Tenant-scoped, replay-safe data migration job and its preview summary."""
    __tablename__="migration_imports"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    public_id: Mapped[str]=mapped_column(String(36),nullable=False,unique=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int|None]=mapped_column(ForeignKey("branches.id"),index=True)
    scope_key: Mapped[str]=mapped_column(String(40),nullable=False,default="company")
    import_type: Mapped[str]=mapped_column(String(40),nullable=False,index=True)
    source_name: Mapped[str]=mapped_column(String(255),nullable=False)
    content_hash: Mapped[str]=mapped_column(String(64),nullable=False)
    mapping: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False,default=dict)
    source_rows: Mapped[list]=mapped_column(JSON_DOCUMENT,nullable=False,default=list)
    status: Mapped[str]=mapped_column(String(20),nullable=False,default="PREVIEW",index=True)
    total_count: Mapped[int]=mapped_column(Integer,nullable=False,default=0)
    valid_count: Mapped[int]=mapped_column(Integer,nullable=False,default=0)
    warning_count: Mapped[int]=mapped_column(Integer,nullable=False,default=0)
    error_count: Mapped[int]=mapped_column(Integer,nullable=False,default=0)
    applied_count: Mapped[int]=mapped_column(Integer,nullable=False,default=0)
    created_by_user_id: Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False)
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    applied_at_utc: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    __table_args__=(UniqueConstraint("company_id","scope_key","import_type","content_hash",name="uq_migration_replay"),Index("ix_migration_history","company_id","created_at_utc","id"))


class MigrationImportError(Base):
    __tablename__="migration_import_errors"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    import_id: Mapped[int]=mapped_column(ForeignKey("migration_imports.id",ondelete="CASCADE"),nullable=False,index=True)
    row_number: Mapped[int]=mapped_column(Integer,nullable=False)
    severity: Mapped[str]=mapped_column(String(10),nullable=False)
    message: Mapped[str]=mapped_column(Text,nullable=False)
    source_row: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False,default=dict)


class CloudSaleRequest(Base):
    """Persistent idempotency record for a Cloud-user-originated sale."""
    __tablename__ = "cloud_sale_requests"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("cloud_users.id"), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    sale_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "idempotency_key"),)


class CloudPosSession(Base):
    """Connected browser cashier custody session (not a device-sync projection)."""
    __tablename__ = "cloud_pos_sessions"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("cloud_users.id"), nullable=False, index=True)
    public_id: Mapped[str] = mapped_column(String(36), nullable=False)
    display_number: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="OPEN")
    # Populated only while OPEN. Multiple NULL values permit retained history.
    open_user_id: Mapped[int | None] = mapped_column(ForeignKey("cloud_users.id"))
    opening_cash: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    expected_cash: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    counted_cash: Mapped[float | None] = mapped_column(Numeric(18, 2))
    variance: Mapped[float | None] = mapped_column(Numeric(18, 2))
    opened_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now_utc)
    closed_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("company_id", "public_id"),
                      UniqueConstraint("company_id", "open_user_id"),)


class CloudDrawerMovement(Base):
    """Immutable connected drawer movement with a durable source identity."""
    __tablename__ = "cloud_drawer_movements"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("cloud_pos_sessions.id"), nullable=False, index=True)
    public_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_key: Mapped[str] = mapped_column(String(120), nullable=False)
    movement_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    direction: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_global_id: Mapped[str | None] = mapped_column(String(36))
    recorded_by_user_id: Mapped[int] = mapped_column(ForeignKey("cloud_users.id"), nullable=False)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now_utc)
    __table_args__ = (UniqueConstraint("company_id", "public_id"),
                      UniqueConstraint("company_id", "source_key"),)


class CloudUserBranch(Base):
    __tablename__ = "cloud_user_branches"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("cloud_users.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True)
    __table_args__ = (UniqueConstraint("user_id", "branch_id"),)


class CloudLoginAttempt(Base):
    __tablename__ = "cloud_login_attempts"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    identity: Mapped[str] = mapped_column(String(254), nullable=False, index=True)
    remote_address: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    succeeded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attempted_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False, index=True)


class InventoryCategory(Base):
    __tablename__ = "inventory_categories"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "name"),)


class ProductBarcode(Base):
    """Indexed company-scoped barcode registry for operational Cloud products."""
    __tablename__ = "product_barcodes"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    barcode: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "barcode"),
                      UniqueConstraint("company_id", "product_global_id"))


class InventoryAudit(Base):
    __tablename__ = "inventory_audit"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("cloud_users.id"), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_global_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    details: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False, index=True)


class CustomerLedgerEntry(Base):
    """Immutable customer-receivable journal: debit increases Udhar, credit reduces it."""
    __tablename__ = "customer_ledger_entries"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    customer_global_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    entry_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    reference: Mapped[str] = mapped_column(String(100), nullable=False)
    display_number: Mapped[str | None] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    debit: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    credit: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("cloud_users.id"), index=True)
    reversal_of_id: Mapped[int | None] = mapped_column(ForeignKey("customer_ledger_entries.id"), index=True)
    __table_args__ = (UniqueConstraint("company_id", "entry_type", "reference"),)


class CustomerPaymentRequest(Base):
    """Idempotency gate for browser retries/double-clicks on received payments."""
    __tablename__ = "customer_payment_requests"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("cloud_users.id"), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    ledger_entry_id: Mapped[int] = mapped_column(ForeignKey("customer_ledger_entries.id"), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "idempotency_key"),)


class VendorLedgerEntry(Base):
    """Immutable payable journal: credit increases amount owed; debit reduces it."""
    __tablename__="vendor_ledger_entries"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    vendor_global_id: Mapped[str]=mapped_column(String(36),nullable=False,index=True)
    entry_type: Mapped[str]=mapped_column(String(40),nullable=False,index=True)
    reference: Mapped[str]=mapped_column(String(100),nullable=False)
    display_number: Mapped[str|None]=mapped_column(String(40))
    description: Mapped[str]=mapped_column(String(300),default="",nullable=False)
    debit: Mapped[float]=mapped_column(Numeric(18,2),default=0,nullable=False)
    credit: Mapped[float]=mapped_column(Numeric(18,2),default=0,nullable=False)
    payment_method: Mapped[str]=mapped_column(String(30),default="",nullable=False)
    notes: Mapped[str]=mapped_column(Text,default="",nullable=False)
    occurred_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,index=True)
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
    created_by_user_id: Mapped[int|None]=mapped_column(ForeignKey("cloud_users.id"),index=True)
    reversal_of_id: Mapped[int|None]=mapped_column(ForeignKey("vendor_ledger_entries.id"),index=True)
    __table_args__=(UniqueConstraint("company_id","entry_type","reference"),)


class VendorPaymentRequest(Base):
    __tablename__="vendor_payment_requests"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False,index=True)
    idempotency_key: Mapped[str]=mapped_column(String(100),nullable=False)
    ledger_entry_id: Mapped[int]=mapped_column(ForeignKey("vendor_ledger_entries.id"),nullable=False)
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
    __table_args__=(UniqueConstraint("company_id","idempotency_key"),)


class CloudPurchaseDraft(Base):
    __tablename__="cloud_purchase_drafts"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    vendor_global_id: Mapped[str]=mapped_column(String(36),nullable=False,index=True)
    global_id: Mapped[str]=mapped_column(String(36),nullable=False,unique=True)
    purchase_number: Mapped[str]=mapped_column(String(100),nullable=False)
    supplier_reference: Mapped[str]=mapped_column(String(100),default="",nullable=False)
    purchase_date: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False)
    due_date: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    notes: Mapped[str]=mapped_column(Text,default="",nullable=False)
    status: Mapped[str]=mapped_column(String(30),default="DRAFT",nullable=False,index=True)
    discount: Mapped[float]=mapped_column(Numeric(18,2),default=0,nullable=False)
    amount_paid: Mapped[float]=mapped_column(Numeric(18,2),default=0,nullable=False)
    payment_method: Mapped[str]=mapped_column(String(30),default="CASH",nullable=False)
    subtotal: Mapped[float]=mapped_column(Numeric(18,2),default=0,nullable=False)
    grand_total: Mapped[float]=mapped_column(Numeric(18,2),default=0,nullable=False)
    created_by_user_id: Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False,index=True)
    posted_by_user_id: Mapped[int|None]=mapped_column(ForeignKey("cloud_users.id"))
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
    updated_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
    posted_at_utc: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    __table_args__=(UniqueConstraint("company_id","purchase_number"),)


class CloudPurchaseDraftLine(Base):
    __tablename__="cloud_purchase_draft_lines"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    purchase_id: Mapped[int]=mapped_column(ForeignKey("cloud_purchase_drafts.id",ondelete="CASCADE"),nullable=False,index=True)
    product_global_id: Mapped[str]=mapped_column(String(36),nullable=False,index=True)
    product_name: Mapped[str]=mapped_column(String(250),nullable=False)
    quantity: Mapped[float]=mapped_column(Numeric(18,4),nullable=False)
    foc_quantity: Mapped[float]=mapped_column(Numeric(18,4),default=0,nullable=False)
    purchase_rate: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    sale_price: Mapped[float]=mapped_column(Numeric(18,2),default=0,nullable=False)
    discount_percent: Mapped[float]=mapped_column(Numeric(7,4),default=0,nullable=False)
    update_sale_price: Mapped[bool]=mapped_column(Boolean,default=False,nullable=False)
    line_amount: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    __table_args__=(UniqueConstraint("purchase_id","product_global_id"),)


class PurchasePostRequest(Base):
    __tablename__="purchase_post_requests"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    purchase_id: Mapped[int]=mapped_column(ForeignKey("cloud_purchase_drafts.id"),nullable=False,index=True)
    idempotency_key: Mapped[str]=mapped_column(String(100),nullable=False)
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
    __table_args__=(UniqueConstraint("company_id","idempotency_key"),UniqueConstraint("purchase_id"),)


class RestaurantCustomerPaymentProjection(Base):
    __tablename__="restaurant_customer_payment_projections"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    device_id: Mapped[int]=mapped_column(ForeignKey("devices.id"),nullable=False,index=True)
    customer_payment_global_id: Mapped[str]=mapped_column(String(36),nullable=False)
    customer_global_id: Mapped[str]=mapped_column(String(36),nullable=False,index=True)
    amount: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    unallocated_amount: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    recorded_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False)
    payload: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False)
    __table_args__=(UniqueConstraint("company_id","customer_payment_global_id"),)


class RestaurantCustomerPaymentAllocationProjection(Base):
    __tablename__="restaurant_customer_payment_allocation_projections"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    customer_payment_global_id: Mapped[str]=mapped_column(String(36),nullable=False)
    allocation_global_id: Mapped[str]=mapped_column(String(36),nullable=False)
    receivable_source_type: Mapped[str]=mapped_column(String(40),nullable=False)
    receivable_source_global_id: Mapped[str]=mapped_column(String(36),nullable=False,index=True)
    allocated_amount: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    __table_args__=(UniqueConstraint("company_id","allocation_global_id"),)


class RestaurantPosSessionProjection(Base):
    __tablename__="restaurant_pos_session_projections"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    device_id: Mapped[int]=mapped_column(ForeignKey("devices.id"),nullable=False,index=True)
    pos_session_global_id: Mapped[str]=mapped_column(String(36),nullable=False)
    status: Mapped[str]=mapped_column(String(10),nullable=False)
    opened_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False)
    closed_at_utc: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    opening_cash: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    expected_cash: Mapped[float|None]=mapped_column(Numeric(18,2))
    counted_cash: Mapped[float|None]=mapped_column(Numeric(18,2))
    variance: Mapped[float|None]=mapped_column(Numeric(18,2))
    payload: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False)
    __table_args__=(UniqueConstraint("company_id","pos_session_global_id"),)


class RestaurantDrawerMovementProjection(Base):
    __tablename__="restaurant_drawer_movement_projections"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    device_id: Mapped[int]=mapped_column(ForeignKey("devices.id"),nullable=False,index=True)
    drawer_movement_global_id: Mapped[str]=mapped_column(String(36),nullable=False)
    pos_session_global_id: Mapped[str]=mapped_column(String(36),nullable=False,index=True)
    movement_kind: Mapped[str]=mapped_column(String(50),nullable=False)
    direction: Mapped[str]=mapped_column(String(3),nullable=False)
    amount: Mapped[float]=mapped_column(Numeric(18,2),nullable=False)
    occurred_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False)
    source_global_id: Mapped[str|None]=mapped_column(String(36))
    payload: Mapped[dict]=mapped_column(JSON_DOCUMENT,nullable=False)
    __table_args__=(UniqueConstraint("company_id","drawer_movement_global_id"),)


class CloudBackupRun(Base):
    """Audit record for an encrypted PostgreSQL dump uploaded by the backup worker.

    Storage credentials deliberately never enter this table or the web UI.
    """
    __tablename__="cloud_backup_runs"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    status: Mapped[str]=mapped_column(String(20),nullable=False,index=True)
    object_key: Mapped[str]=mapped_column(String(600),default="",nullable=False)
    checksum_sha256: Mapped[str]=mapped_column(String(64),default="",nullable=False)
    size_bytes: Mapped[int]=mapped_column(BigInteger,default=0,nullable=False)
    message: Mapped[str]=mapped_column(String(1000),default="",nullable=False)
    started_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
    completed_at_utc: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))


class KitchenPrinter(Base):
    """One outbound print-agent registration per restaurant branch."""
    __tablename__="kitchen_printers"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    name: Mapped[str]=mapped_column(String(160),nullable=False)
    token_hash: Mapped[str]=mapped_column(String(64),nullable=False,unique=True)
    paper_width: Mapped[int]=mapped_column(Integer,nullable=False,default=80)
    auto_print: Mapped[bool]=mapped_column(Boolean,nullable=False,default=True)
    is_active: Mapped[bool]=mapped_column(Boolean,nullable=False,default=True)
    last_seen_at_utc: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
    __table_args__=(UniqueConstraint("company_id","branch_id"),)


class KitchenPrintJob(Base):
    """Durable KOT delivery record; spool acceptance is not physical-print proof."""
    __tablename__="kitchen_print_jobs"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    branch_id: Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True)
    printer_id: Mapped[int|None]=mapped_column(ForeignKey("kitchen_printers.id"),index=True)
    ticket_id: Mapped[int|None]=mapped_column(ForeignKey("online_kitchen_tickets.id"),index=True)
    public_id: Mapped[str]=mapped_column(String(36),nullable=False,unique=True)
    status: Mapped[str]=mapped_column(String(30),nullable=False,index=True,default="PENDING")
    job_kind: Mapped[str]=mapped_column(String(20),nullable=False,default="KOT")
    payload_json: Mapped[str]=mapped_column(Text,nullable=False)
    claim_token_hash: Mapped[str|None]=mapped_column(String(64))
    claimed_at_utc: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    claim_expires_at_utc: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    handed_to_spooler_at_utc: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int]=mapped_column(Integer,nullable=False,default=0)
    last_error: Mapped[str]=mapped_column(String(1000),nullable=False,default="")
    is_reprint: Mapped[bool]=mapped_column(Boolean,nullable=False,default=False)
    reprint_of_job_id: Mapped[int|None]=mapped_column(ForeignKey("kitchen_print_jobs.id"))
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
    updated_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)


class KitchenPrintAudit(Base):
    __tablename__="kitchen_print_audits"
    id: Mapped[int]=mapped_column(PK,primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True)
    job_id: Mapped[int]=mapped_column(ForeignKey("kitchen_print_jobs.id"),nullable=False,index=True)
    action: Mapped[str]=mapped_column(String(40),nullable=False)
    actor: Mapped[str]=mapped_column(String(160),nullable=False)
    detail: Mapped[str]=mapped_column(String(1000),nullable=False,default="")
    created_at_utc: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now_utc,nullable=False)
