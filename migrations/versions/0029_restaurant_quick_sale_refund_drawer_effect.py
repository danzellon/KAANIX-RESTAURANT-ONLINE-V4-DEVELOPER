"""Add reporting-only Cash refund drawer-effect evidence.

Revision ID: 0029_restaurant_quick_sale_refund_drawer_effect
Revises: 0028_restaurant_quick_sale_refund_sync
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0029_restaurant_quick_sale_refund_drawer_effect"
down_revision = "0028_restaurant_quick_sale_refund_sync"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_quick_sale_refund_drawer_effect_projections" not in tables:
        op.create_table(
            "restaurant_quick_sale_refund_drawer_effect_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False),
            sa.Column("refund_global_id", sa.String(36), nullable=False),
            sa.Column("effect_key", sa.String(160), nullable=False),
            sa.Column("session_global_id", sa.String(36), nullable=False),
            sa.Column("direction", sa.String(8), nullable=False),
            sa.Column("amount", sa.Numeric(18, 2), nullable=False),
            sa.Column("occurred_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("payload", JSON, nullable=False),
            sa.UniqueConstraint("event_id", "effect_key"),
            sa.UniqueConstraint("company_id", "effect_key"),
        )
        op.create_index(
            "ix_restaurant_quick_sale_refund_drawer_scope",
            "restaurant_quick_sale_refund_drawer_effect_projections",
            ["company_id", "branch_id", "refund_global_id"],
        )


def downgrade():
    raise RuntimeError("Quick Sale refund drawer-effect history is retained")
