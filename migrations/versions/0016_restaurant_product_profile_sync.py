"""Phase 9G normalized, stock-free Restaurant product/menu profile projection."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0016_restaurant_product_profile_sync"
down_revision = "0015_restaurant_customer_profile_email"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_product_profile_projections" not in tables:
        op.create_table(
            "restaurant_product_profile_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("product_global_id", sa.String(36), nullable=False),
            sa.Column("name", sa.String(250), nullable=False),
            sa.Column("sku", sa.String(250), nullable=False),
            sa.Column("barcode", sa.String(250), nullable=False),
            sa.Column("barcode_type", sa.String(40), nullable=False),
            sa.Column("category", sa.String(250), nullable=False),
            sa.Column("selling_price", sa.Numeric(18, 2), nullable=False),
            sa.Column("is_menu_item", sa.Boolean(), nullable=False),
            sa.Column("is_kitchen_item", sa.Boolean(), nullable=False),
            sa.Column("menu_display_name", sa.String(250), nullable=False),
            sa.Column("menu_sequence", sa.Integer(), nullable=False),
            sa.Column("inventory_mode", sa.String(40), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revision_event_id", sa.String(36), nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("company_id", "product_global_id"),
        )
        op.create_index("ix_restaurant_product_profile_scope", "restaurant_product_profile_projections",
                        ["company_id", "branch_id", "is_active", "category", "name"])
    if "restaurant_product_profile_conflicts" not in tables:
        op.create_table(
            "restaurant_product_profile_conflicts",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("product_global_id", sa.String(36), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False, unique=True),
            sa.Column("received_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("current_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("reason", sa.String(80), nullable=False),
            sa.Column("payload", JSON, nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_restaurant_product_profile_conflicts_scope", "restaurant_product_profile_conflicts",
                        ["company_id", "branch_id", "product_global_id", "id"])


def downgrade():
    raise RuntimeError("Restaurant product profile sync records are retained; downgrade is intentionally unsupported")
