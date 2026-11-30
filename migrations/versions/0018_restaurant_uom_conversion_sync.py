"""Phase 9I normalized Restaurant UOM conversion relationships only."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0018_restaurant_uom_conversion_sync"
down_revision = "0017_restaurant_uom_config_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_uom_conversion_projections" not in tables:
        op.create_table(
            "restaurant_uom_conversion_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("conversion_global_id", sa.String(36), nullable=False),
            sa.Column("from_uom_global_id", sa.String(36), nullable=False),
            sa.Column("to_uom_global_id", sa.String(36), nullable=False),
            sa.Column("factor", sa.String(64), nullable=False),
            sa.Column("product_global_id", sa.String(36), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revision_event_id", sa.String(36), nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("company_id", "conversion_global_id"),
        )
        op.create_index("ix_restaurant_uom_conversion_scope", "restaurant_uom_conversion_projections",
                        ["company_id", "branch_id", "is_active", "from_uom_global_id", "to_uom_global_id"])
    if "restaurant_uom_conversion_conflicts" not in tables:
        op.create_table(
            "restaurant_uom_conversion_conflicts",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("conversion_global_id", sa.String(36), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False, unique=True),
            sa.Column("received_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("current_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("reason", sa.String(80), nullable=False),
            sa.Column("payload", JSON, nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_restaurant_uom_conversion_conflicts_scope", "restaurant_uom_conversion_conflicts",
                        ["company_id", "branch_id", "conversion_global_id", "id"])


def downgrade():
    raise RuntimeError("Restaurant UOM conversion sync records are retained; downgrade is intentionally unsupported")
