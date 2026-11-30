"""Reporting-only post-settlement Dine-In refund and correction projections."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0037_restaurant_dine_in_post_settlement_sync"
down_revision = "0036_restaurant_customer_receivable_drawer_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _create(name, columns, unique):
    if name not in set(sa.inspect(op.get_bind()).get_table_names()):
        op.create_table(name, sa.Column("id", sa.BigInteger(), primary_key=True), *columns, sa.UniqueConstraint(*unique))


def upgrade():
    scope = [sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
             sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
             sa.Column("device_id", sa.BigInteger(), sa.ForeignKey("devices.id"), nullable=False)]
    _create("restaurant_dine_in_refund_projections", scope + [
        sa.Column("refund_global_id", sa.String(36), nullable=False), sa.Column("order_global_id", sa.String(36), nullable=False),
        sa.Column("bill_global_id", sa.String(36), nullable=False), sa.Column("payment_global_id", sa.String(36), nullable=False),
        sa.Column("split_global_id", sa.String(36)), sa.Column("customer_global_id", sa.String(36)),
        sa.Column("pos_session_global_id", sa.String(36)), sa.Column("refund_method", sa.String(24), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False), sa.Column("refunded_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", JSON, nullable=False)], ("company_id", "refund_global_id"))
    _create("restaurant_dine_in_correction_projections", scope + [
        sa.Column("correction_global_id", sa.String(36), nullable=False), sa.Column("order_global_id", sa.String(36), nullable=False),
        sa.Column("bill_global_id", sa.String(36), nullable=False), sa.Column("original_total", sa.Numeric(18, 2), nullable=False),
        sa.Column("corrected_total", sa.Numeric(18, 2), nullable=False), sa.Column("settlement_difference", sa.Numeric(18, 2), nullable=False),
        sa.Column("corrected_at_utc", sa.DateTime(timezone=True), nullable=False), sa.Column("payload", JSON, nullable=False)], ("company_id", "correction_global_id"))


def downgrade():
    raise RuntimeError("Immutable Restaurant Dine-In post-settlement reporting history is retained")
