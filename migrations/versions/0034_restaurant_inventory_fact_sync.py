"""Add reporting-only immutable Restaurant inventory operation projections."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0034_restaurant_inventory_fact_sync"
down_revision = "0033_restaurant_dine_in_cancellation_settlement_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_inventory_operation_projections" not in tables:
        op.create_table("restaurant_inventory_operation_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("device_id", sa.BigInteger(), sa.ForeignKey("devices.id"), nullable=False),
            sa.Column("operation_global_id", sa.String(36), nullable=False),
            sa.Column("operation_kind", sa.String(40), nullable=False),
            sa.Column("event_type", sa.String(90), nullable=False),
            sa.Column("reference", sa.String(160), nullable=False),
            sa.Column("committed_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_event_id", sa.String(36), nullable=False),
            sa.Column("payload", JSON, nullable=False),
            sa.UniqueConstraint("company_id", "operation_global_id"))
        op.create_index("ix_restaurant_inventory_operation_scope", "restaurant_inventory_operation_projections",
                        ["company_id", "branch_id", "operation_kind", "committed_at_utc"])
    if "restaurant_inventory_effect_projections" not in tables:
        op.create_table("restaurant_inventory_effect_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("device_id", sa.BigInteger(), sa.ForeignKey("devices.id"), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False),
            sa.Column("operation_global_id", sa.String(36), nullable=False),
            sa.Column("effect_key", sa.String(160), nullable=False),
            sa.Column("warehouse_global_id", sa.String(36), nullable=False),
            sa.Column("product_global_id", sa.String(36), nullable=False),
            sa.Column("quantity_delta", sa.Numeric(18, 6), nullable=False),
            sa.Column("effect_kind", sa.String(60), nullable=False),
            sa.Column("occurred_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("payload", JSON, nullable=False),
            sa.UniqueConstraint("company_id", "effect_key"))
        op.create_index("ix_restaurant_inventory_effect_scope", "restaurant_inventory_effect_projections",
                        ["company_id", "branch_id", "warehouse_global_id", "product_global_id", "occurred_at_utc"])


def downgrade():
    raise RuntimeError("Immutable Restaurant inventory fact history is retained")
