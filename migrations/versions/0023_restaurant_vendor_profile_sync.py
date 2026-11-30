"""Phase 9N Vendor master/profile projection only."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0023_restaurant_vendor_profile_sync"
down_revision = "0022_restaurant_product_item_type_relation_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_vendor_profile_projections" not in tables:
        op.create_table("restaurant_vendor_profile_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("vendor_global_id", sa.String(36), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("contact", sa.String(100), nullable=False, server_default=""),
            sa.Column("address", sa.Text(), nullable=False, server_default=""),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revision_event_id", sa.String(36), nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("company_id", "vendor_global_id"))
        op.create_index("ix_restaurant_vendor_profile_scope", "restaurant_vendor_profile_projections",
                        ["company_id", "branch_id", "is_active", "name"])
    if "restaurant_vendor_profile_conflicts" not in tables:
        op.create_table("restaurant_vendor_profile_conflicts",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("vendor_global_id", sa.String(36), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False, unique=True),
            sa.Column("received_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("current_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("reason", sa.String(80), nullable=False), sa.Column("payload", JSON, nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False))
        op.create_index("ix_restaurant_vendor_profile_conflicts_scope", "restaurant_vendor_profile_conflicts",
                        ["company_id", "branch_id", "vendor_global_id", "id"])


def downgrade():
    raise RuntimeError("Restaurant Vendor profile sync records are retained; downgrade is intentionally unsupported")
