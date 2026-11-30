"""Phase 9V immutable Restaurant Quick Sale void reporting projections."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0027_restaurant_quick_sale_void_sync"
down_revision = "0026_restaurant_quick_sale_return_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_quick_sale_void_projections" not in tables:
        op.create_table("restaurant_quick_sale_void_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("void_global_id", sa.String(36), nullable=False),
            sa.Column("original_sale_global_id", sa.String(36), nullable=False),
            sa.Column("voided_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_event_id", sa.String(36), nullable=False),
            sa.Column("payload", JSON, nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("company_id", "void_global_id"),
            sa.UniqueConstraint("company_id", "original_sale_global_id"))
        op.create_index("ix_restaurant_quick_sale_void_scope", "restaurant_quick_sale_void_projections",
                        ["company_id", "branch_id", "original_sale_global_id", "voided_at_utc"])
    if "restaurant_quick_sale_void_inventory_effect_projections" not in tables:
        op.create_table("restaurant_quick_sale_void_inventory_effect_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False),
            sa.Column("void_global_id", sa.String(36), nullable=False),
            sa.Column("original_sale_global_id", sa.String(36), nullable=False),
            sa.Column("effect_key", sa.String(160), nullable=False),
            sa.Column("source_sale_line_global_id", sa.String(36), nullable=False),
            sa.Column("warehouse_global_id", sa.String(36), nullable=False),
            sa.Column("product_global_id", sa.String(36), nullable=False),
            sa.Column("quantity_delta", sa.Numeric(18, 6), nullable=False),
            sa.Column("effect_kind", sa.String(40), nullable=False),
            sa.Column("inventory_mode_at_sale", sa.String(20), nullable=False),
            sa.Column("recipe_global_id", sa.String(36)),
            sa.Column("recipe_version_number", sa.Integer()),
            sa.Column("occurred_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("payload", JSON, nullable=False),
            sa.UniqueConstraint("event_id", "effect_key"))
        op.create_index("ix_restaurant_quick_sale_void_effect_scope", "restaurant_quick_sale_void_inventory_effect_projections",
                        ["company_id", "branch_id", "product_global_id", "occurred_at_utc"])


def downgrade():
    raise RuntimeError("Restaurant Quick Sale void history is retained; downgrade is intentionally unsupported")
