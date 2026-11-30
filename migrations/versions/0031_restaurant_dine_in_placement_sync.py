"""Add reporting-only immutable Dine-In placement projections."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0031_restaurant_dine_in_placement_sync"
down_revision = "0030_restaurant_quick_sale_correction_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_dine_in_order_projections" not in tables:
        op.create_table("restaurant_dine_in_order_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("order_global_id", sa.String(36), nullable=False),
            sa.Column("floor_global_id", sa.String(36), nullable=False),
            sa.Column("table_global_id", sa.String(36), nullable=False),
            sa.Column("warehouse_global_id", sa.String(36), nullable=False),
            sa.Column("first_placement_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_event_id", sa.String(36), nullable=False),
            sa.UniqueConstraint("company_id", "order_global_id"))
    if "restaurant_dine_in_placement_projections" not in tables:
        op.create_table("restaurant_dine_in_placement_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("device_id", sa.BigInteger(), sa.ForeignKey("devices.id"), nullable=False),
            sa.Column("placement_global_id", sa.String(36), nullable=False), sa.Column("order_global_id", sa.String(36), nullable=False),
            sa.Column("floor_global_id", sa.String(36), nullable=False), sa.Column("table_global_id", sa.String(36), nullable=False),
            sa.Column("warehouse_global_id", sa.String(36), nullable=False), sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("committed_at_utc", sa.DateTime(timezone=True), nullable=False), sa.Column("created_event_id", sa.String(36), nullable=False),
            sa.Column("payload", JSON, nullable=False), sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("company_id", "placement_global_id"), sa.UniqueConstraint("company_id", "order_global_id", "revision"))
        op.create_index("ix_restaurant_dine_in_placement_scope", "restaurant_dine_in_placement_projections", ["company_id", "branch_id", "order_global_id", "committed_at_utc"])
    if "restaurant_dine_in_placement_line_projections" not in tables:
        op.create_table("restaurant_dine_in_placement_line_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True), sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False), sa.Column("placement_global_id", sa.String(36), nullable=False),
            sa.Column("order_line_global_id", sa.String(36), nullable=False), sa.Column("product_global_id", sa.String(36), nullable=False),
            sa.Column("quantity_placed", sa.Numeric(18, 6), nullable=False), sa.Column("inventory_mode_at_placement", sa.String(20), nullable=False), sa.Column("data", JSON, nullable=False),
            sa.UniqueConstraint("company_id", "placement_global_id", "order_line_global_id"))
        op.create_index("ix_restaurant_dine_in_placement_line_scope", "restaurant_dine_in_placement_line_projections", ["company_id", "branch_id", "placement_global_id"])
    if "restaurant_dine_in_placement_inventory_effect_projections" not in tables:
        op.create_table("restaurant_dine_in_placement_inventory_effect_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True), sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False), sa.Column("device_id", sa.BigInteger(), sa.ForeignKey("devices.id"), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False), sa.Column("placement_global_id", sa.String(36), nullable=False), sa.Column("effect_key", sa.String(160), nullable=False),
            sa.Column("source_order_line_global_id", sa.String(36), nullable=False), sa.Column("warehouse_global_id", sa.String(36), nullable=False), sa.Column("product_global_id", sa.String(36), nullable=False),
            sa.Column("quantity_delta", sa.Numeric(18, 6), nullable=False), sa.Column("effect_kind", sa.String(60), nullable=False), sa.Column("inventory_mode_at_placement", sa.String(20), nullable=False),
            sa.Column("recipe_global_id", sa.String(36)), sa.Column("recipe_version_global_id", sa.String(36)), sa.Column("occurred_at_utc", sa.DateTime(timezone=True), nullable=False), sa.Column("payload", JSON, nullable=False),
            sa.UniqueConstraint("company_id", "effect_key"))
        op.create_index("ix_restaurant_dine_in_placement_effect_scope", "restaurant_dine_in_placement_inventory_effect_projections", ["company_id", "branch_id", "product_global_id", "occurred_at_utc"])


def downgrade():
    raise RuntimeError("Dine-In placement fact history is retained; downgrade is intentionally unsupported")
