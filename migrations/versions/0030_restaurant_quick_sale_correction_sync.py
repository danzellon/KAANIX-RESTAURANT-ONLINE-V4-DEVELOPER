"""Add reporting-only Quick Sale correction relationships.

Revision ID: 0030_restaurant_quick_sale_correction_sync
Revises: 0029_restaurant_quick_sale_refund_drawer_effect
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0030_restaurant_quick_sale_correction_sync"
down_revision = "0029_restaurant_quick_sale_refund_drawer_effect"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_quick_sale_correction_projections" not in tables:
        op.create_table(
            "restaurant_quick_sale_correction_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("correction_global_id", sa.String(36), nullable=False),
            sa.Column("original_sale_global_id", sa.String(36), nullable=False),
            sa.Column("replacement_sale_global_id", sa.String(36), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("corrected_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("original_total", sa.Numeric(18, 2), nullable=False),
            sa.Column("replacement_total", sa.Numeric(18, 2), nullable=False),
            sa.Column("settlement_difference", sa.Numeric(18, 2), nullable=False),
            sa.Column("created_event_id", sa.String(36), nullable=False),
            sa.Column("payload", JSON, nullable=False),
            sa.UniqueConstraint("company_id", "correction_global_id"),
            sa.UniqueConstraint("company_id", "original_sale_global_id"),
            sa.UniqueConstraint("company_id", "replacement_sale_global_id"),
        )
        op.create_index(
            "ix_restaurant_quick_sale_correction_scope",
            "restaurant_quick_sale_correction_projections",
            ["company_id", "branch_id", "original_sale_global_id", "corrected_at_utc"],
        )


def downgrade():
    raise RuntimeError("Quick Sale correction relationship history is retained")
