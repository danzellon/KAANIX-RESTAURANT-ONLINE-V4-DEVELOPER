"""Add reporting-only immutable Dine-In bill, payment, and reversal projections."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0032_restaurant_dine_in_financial_sync"
down_revision = "0031_restaurant_dine_in_placement_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_dine_in_bill_projections" not in tables:
        op.create_table("restaurant_dine_in_bill_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True), sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False), sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False), sa.Column("device_id", sa.BigInteger(), sa.ForeignKey("devices.id"), nullable=False), sa.Column("bill_global_id", sa.String(36), nullable=False), sa.Column("order_global_id", sa.String(36), nullable=False), sa.Column("customer_global_id", sa.String(36)), sa.Column("bill_number", sa.String(120), nullable=False), sa.Column("issued_at_utc", sa.DateTime(timezone=True), nullable=False), sa.Column("subtotal", sa.Numeric(18,2), nullable=False), sa.Column("discount_amount", sa.Numeric(18,2), nullable=False), sa.Column("tax_amount", sa.Numeric(18,2), nullable=False), sa.Column("total_amount", sa.Numeric(18,2), nullable=False), sa.Column("created_event_id", sa.String(36), nullable=False), sa.Column("payload", JSON, nullable=False), sa.UniqueConstraint("company_id","bill_global_id"))
    if "restaurant_dine_in_bill_line_projections" not in tables:
        op.create_table("restaurant_dine_in_bill_line_projections", sa.Column("id",sa.BigInteger(),primary_key=True),sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False),sa.Column("bill_global_id",sa.String(36),nullable=False),sa.Column("bill_line_global_id",sa.String(36),nullable=False),sa.Column("product_global_id",sa.String(36),nullable=False),sa.Column("data",JSON,nullable=False),sa.UniqueConstraint("company_id","bill_line_global_id"))
    for table, identity, timestamp in (("restaurant_dine_in_payment_projections","payment_global_id","paid_at_utc"),("restaurant_dine_in_payment_reversal_projections","payment_reversal_global_id","reversed_at_utc")):
        if table not in tables:
            columns=[sa.Column("id",sa.BigInteger(),primary_key=True),sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False),sa.Column("device_id",sa.BigInteger(),sa.ForeignKey("devices.id"),nullable=False),sa.Column(identity,sa.String(36),nullable=False)]
            if identity != "payment_global_id": columns.append(sa.Column("payment_global_id",sa.String(36),nullable=False))
            columns += [sa.Column("bill_global_id",sa.String(36),nullable=False),sa.Column("order_global_id",sa.String(36),nullable=False),sa.Column("payment_method",sa.String(30),nullable=False),sa.Column("amount",sa.Numeric(18,2),nullable=False),sa.Column(timestamp,sa.DateTime(timezone=True),nullable=False),sa.Column("payload",JSON,nullable=False),sa.UniqueConstraint("company_id",identity)]
            op.create_table(table, *columns)


def downgrade():
    raise RuntimeError("Dine-In financial fact history is retained; downgrade is intentionally unsupported")
