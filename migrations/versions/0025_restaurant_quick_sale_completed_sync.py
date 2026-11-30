"""Phase 9R immutable Restaurant Quick Sale completed-fact reporting projections."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0025_restaurant_quick_sale_completed_sync"
down_revision = "0024_restaurant_expense_fact_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_quick_sale_projections" not in tables:
        op.create_table("restaurant_quick_sale_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("sale_global_id", sa.String(36), nullable=False),
            sa.Column("invoice_number", sa.String(100), nullable=False), sa.Column("customer_global_id", sa.String(36)),
            sa.Column("payment_method", sa.String(20), nullable=False),
            sa.Column("subtotal", sa.Numeric(18, 2), nullable=False), sa.Column("discount_type", sa.String(20), nullable=False),
            sa.Column("discount_value", sa.Numeric(18, 2), nullable=False), sa.Column("discount_amount", sa.Numeric(18, 2), nullable=False),
            sa.Column("net_total", sa.Numeric(18, 2), nullable=False),
            sa.Column("completed_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_event_id", sa.String(36), nullable=False), sa.Column("payload", JSON, nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("company_id", "sale_global_id"))
        op.create_index("ix_restaurant_quick_sale_scope", "restaurant_quick_sale_projections", ["company_id", "branch_id", "completed_at_utc", "payment_method"])
    if "restaurant_quick_sale_line_projections" not in tables:
        op.create_table("restaurant_quick_sale_line_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("sale_global_id", sa.String(36), nullable=False), sa.Column("sale_line_global_id", sa.String(36), nullable=False),
            sa.Column("product_global_id", sa.String(36), nullable=False), sa.Column("warehouse_global_id", sa.String(36), nullable=False),
            sa.Column("quantity", sa.Numeric(18, 6), nullable=False), sa.Column("unit_price", sa.Numeric(18, 2), nullable=False),
            sa.Column("unit_cost", sa.Numeric(18, 2), nullable=False), sa.Column("line_discount", sa.Numeric(18, 2), nullable=False),
            sa.Column("net_amount", sa.Numeric(18, 2), nullable=False), sa.Column("inventory_mode_at_sale", sa.String(20), nullable=False),
            sa.UniqueConstraint("company_id", "sale_line_global_id"))
        op.create_index("ix_restaurant_quick_sale_line_scope", "restaurant_quick_sale_line_projections", ["company_id", "branch_id", "sale_global_id", "product_global_id"])
    if "restaurant_quick_sale_inventory_effect_projections" not in tables:
        op.create_table("restaurant_quick_sale_inventory_effect_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False), sa.Column("sale_global_id", sa.String(36), nullable=False),
            sa.Column("effect_key", sa.String(160), nullable=False), sa.Column("source_sale_line_global_id", sa.String(36), nullable=False),
            sa.Column("warehouse_global_id", sa.String(36), nullable=False), sa.Column("product_global_id", sa.String(36), nullable=False),
            sa.Column("quantity_delta", sa.Numeric(18, 6), nullable=False), sa.Column("effect_kind", sa.String(40), nullable=False),
            sa.Column("recipe_global_id", sa.String(36)), sa.Column("recipe_version_number", sa.Integer()),
            sa.Column("occurred_at_utc", sa.DateTime(timezone=True), nullable=False), sa.Column("payload", JSON, nullable=False),
            sa.UniqueConstraint("event_id", "effect_key"))
        op.create_index("ix_restaurant_quick_sale_effect_scope", "restaurant_quick_sale_inventory_effect_projections", ["company_id", "branch_id", "product_global_id", "occurred_at_utc"])


def downgrade():
    raise RuntimeError("Restaurant Quick Sale fact history is retained; downgrade is intentionally unsupported")
