"""Reporting-only Restaurant customer-receivable and cash-custody projections."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0036_restaurant_customer_receivable_drawer_sync"
down_revision = "0035_restaurant_purchase_fact_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _table(name, columns, unique):
    if name not in set(sa.inspect(op.get_bind()).get_table_names()):
        op.create_table(name, sa.Column("id", sa.BigInteger(), primary_key=True), *columns, sa.UniqueConstraint(*unique))


def upgrade():
    scope = [sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
             sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False)]
    _table("restaurant_customer_payment_projections", scope + [sa.Column("device_id", sa.BigInteger(), sa.ForeignKey("devices.id"), nullable=False),sa.Column("customer_payment_global_id", sa.String(36), nullable=False),sa.Column("customer_global_id", sa.String(36), nullable=False),sa.Column("amount", sa.Numeric(18,2), nullable=False),sa.Column("unallocated_amount", sa.Numeric(18,2), nullable=False),sa.Column("recorded_at_utc", sa.DateTime(timezone=True), nullable=False),sa.Column("payload", JSON, nullable=False)], ("company_id","customer_payment_global_id"))
    _table("restaurant_customer_payment_allocation_projections", scope + [sa.Column("customer_payment_global_id",sa.String(36),nullable=False),sa.Column("allocation_global_id",sa.String(36),nullable=False),sa.Column("receivable_source_type",sa.String(40),nullable=False),sa.Column("receivable_source_global_id",sa.String(36),nullable=False),sa.Column("allocated_amount",sa.Numeric(18,2),nullable=False)], ("company_id","allocation_global_id"))
    _table("restaurant_pos_session_projections", scope + [sa.Column("device_id",sa.BigInteger(),sa.ForeignKey("devices.id"),nullable=False),sa.Column("pos_session_global_id",sa.String(36),nullable=False),sa.Column("status",sa.String(10),nullable=False),sa.Column("opened_at_utc",sa.DateTime(timezone=True),nullable=False),sa.Column("closed_at_utc",sa.DateTime(timezone=True)),sa.Column("opening_cash",sa.Numeric(18,2),nullable=False),sa.Column("expected_cash",sa.Numeric(18,2)),sa.Column("counted_cash",sa.Numeric(18,2)),sa.Column("variance",sa.Numeric(18,2)),sa.Column("payload",JSON,nullable=False)], ("company_id","pos_session_global_id"))
    _table("restaurant_drawer_movement_projections", scope + [sa.Column("device_id",sa.BigInteger(),sa.ForeignKey("devices.id"),nullable=False),sa.Column("drawer_movement_global_id",sa.String(36),nullable=False),sa.Column("pos_session_global_id",sa.String(36),nullable=False),sa.Column("movement_kind",sa.String(50),nullable=False),sa.Column("direction",sa.String(3),nullable=False),sa.Column("amount",sa.Numeric(18,2),nullable=False),sa.Column("occurred_at_utc",sa.DateTime(timezone=True),nullable=False),sa.Column("source_global_id",sa.String(36)),sa.Column("payload",JSON,nullable=False)], ("company_id","drawer_movement_global_id"))


def downgrade():
    raise RuntimeError("Immutable Restaurant receivable/cash reporting history is retained")
