"""Add reporting-only Dine-In cancellation correction and settlement projections."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0033_restaurant_dine_in_cancellation_settlement_sync"
down_revision = "0032_restaurant_dine_in_financial_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_dine_in_cancellation_projections" not in tables:
        op.create_table("restaurant_dine_in_cancellation_projections",
            sa.Column("id",sa.BigInteger(),primary_key=True), sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False), sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False), sa.Column("device_id",sa.BigInteger(),sa.ForeignKey("devices.id"),nullable=False), sa.Column("cancellation_global_id",sa.String(36),nullable=False), sa.Column("order_global_id",sa.String(36),nullable=False), sa.Column("source_order_line_global_id",sa.String(36),nullable=False), sa.Column("source_placement_global_id",sa.String(36),nullable=False), sa.Column("product_global_id",sa.String(36),nullable=False), sa.Column("quantity",sa.Numeric(18,6),nullable=False), sa.Column("inventory_mode_at_placement",sa.String(20),nullable=False), sa.Column("disposition",sa.String(30),nullable=False), sa.Column("preparation_state_at_approval",sa.String(20),nullable=False), sa.Column("approved_at_utc",sa.DateTime(timezone=True),nullable=False), sa.Column("created_event_id",sa.String(36),nullable=False), sa.Column("payload",JSON,nullable=False), sa.UniqueConstraint("company_id","cancellation_global_id"))
    if "restaurant_dine_in_cancellation_inventory_effect_projections" not in tables:
        op.create_table("restaurant_dine_in_cancellation_inventory_effect_projections",
            sa.Column("id",sa.BigInteger(),primary_key=True), sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False), sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False), sa.Column("device_id",sa.BigInteger(),sa.ForeignKey("devices.id"),nullable=False), sa.Column("event_id",sa.String(36),nullable=False), sa.Column("cancellation_global_id",sa.String(36),nullable=False), sa.Column("effect_key",sa.String(160),nullable=False), sa.Column("source_placement_global_id",sa.String(36),nullable=False), sa.Column("source_order_line_global_id",sa.String(36),nullable=False), sa.Column("product_global_id",sa.String(36),nullable=False), sa.Column("warehouse_global_id",sa.String(36),nullable=False), sa.Column("inventory_mode",sa.String(20),nullable=False), sa.Column("quantity_delta",sa.Numeric(18,6),nullable=False), sa.Column("occurred_at_utc",sa.DateTime(timezone=True),nullable=False), sa.Column("payload",JSON,nullable=False), sa.UniqueConstraint("company_id","effect_key"))
    if "restaurant_dine_in_settlement_projections" not in tables:
        op.create_table("restaurant_dine_in_settlement_projections",
            sa.Column("id",sa.BigInteger(),primary_key=True), sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False), sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False), sa.Column("device_id",sa.BigInteger(),sa.ForeignKey("devices.id"),nullable=False), sa.Column("settlement_global_id",sa.String(36),nullable=False), sa.Column("order_global_id",sa.String(36),nullable=False), sa.Column("bill_global_id",sa.String(36),nullable=False), sa.Column("floor_global_id",sa.String(36),nullable=False), sa.Column("table_global_id",sa.String(36),nullable=False), sa.Column("settled_at_utc",sa.DateTime(timezone=True),nullable=False), sa.Column("kitchen_override_used",sa.Boolean(),nullable=False), sa.Column("kitchen_override_reason",sa.Text()), sa.Column("created_event_id",sa.String(36),nullable=False), sa.Column("payload",JSON,nullable=False), sa.UniqueConstraint("company_id","settlement_global_id"))


def downgrade():
    raise RuntimeError("Dine-In operational fact history is retained; downgrade is intentionally unsupported")
