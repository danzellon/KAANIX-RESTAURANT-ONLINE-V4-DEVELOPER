"""Reporting-only Restaurant Purchase and Vendor Payment projections."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0035_restaurant_purchase_fact_sync"
down_revision = "0034_restaurant_inventory_fact_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

def upgrade():
    tables=set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_purchase_projections" not in tables:
        op.create_table("restaurant_purchase_projections",sa.Column("id",sa.BigInteger(),primary_key=True),sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False),sa.Column("device_id",sa.BigInteger(),sa.ForeignKey("devices.id"),nullable=False),sa.Column("purchase_global_id",sa.String(36),nullable=False),sa.Column("vendor_global_id",sa.String(36),nullable=False),sa.Column("purchase_number",sa.String(120),nullable=False),sa.Column("committed_at_utc",sa.DateTime(timezone=True),nullable=False),sa.Column("payload",JSON,nullable=False),sa.UniqueConstraint("company_id","purchase_global_id"))
    if "restaurant_purchase_fact_projections" not in tables:
        op.create_table("restaurant_purchase_fact_projections",sa.Column("id",sa.BigInteger(),primary_key=True),sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False),sa.Column("device_id",sa.BigInteger(),sa.ForeignKey("devices.id"),nullable=False),sa.Column("fact_global_id",sa.String(36),nullable=False),sa.Column("purchase_global_id",sa.String(36),nullable=False),sa.Column("fact_kind",sa.String(30),nullable=False),sa.Column("committed_at_utc",sa.DateTime(timezone=True),nullable=False),sa.Column("payload",JSON,nullable=False),sa.UniqueConstraint("company_id","fact_global_id"))
    for table,amount in (("restaurant_purchase_inventory_effect_projections","quantity_delta"),("restaurant_purchase_payable_effect_projections","amount_delta")):
        if table not in tables:
            columns=[sa.Column("id",sa.BigInteger(),primary_key=True),sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False),sa.Column("fact_global_id",sa.String(36),nullable=False),sa.Column("effect_key",sa.String(160),nullable=False)]
            if "inventory" in table: columns += [sa.Column("purchase_line_global_id",sa.String(36),nullable=True),sa.Column("warehouse_global_id",sa.String(36),nullable=False),sa.Column("product_global_id",sa.String(36),nullable=False),sa.Column(amount,sa.Numeric(18,6),nullable=False),sa.Column("effect_kind",sa.String(60),nullable=False)]
            else: columns += [sa.Column("purchase_global_id",sa.String(36),nullable=False),sa.Column("vendor_global_id",sa.String(36),nullable=False),sa.Column(amount,sa.Numeric(18,2),nullable=False),sa.Column("effect_kind",sa.String(60),nullable=False)]
            columns += [sa.Column("payload",JSON,nullable=False),sa.UniqueConstraint("company_id","effect_key")]
            op.create_table(table,*columns)
    if "restaurant_vendor_payment_projections" not in tables:
        op.create_table("restaurant_vendor_payment_projections",sa.Column("id",sa.BigInteger(),primary_key=True),sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False),sa.Column("device_id",sa.BigInteger(),sa.ForeignKey("devices.id"),nullable=False),sa.Column("vendor_payment_global_id",sa.String(36),nullable=False),sa.Column("vendor_global_id",sa.String(36),nullable=False),sa.Column("amount",sa.Numeric(18,2),nullable=False),sa.Column("unallocated_amount",sa.Numeric(18,2),nullable=False),sa.Column("recorded_at_utc",sa.DateTime(timezone=True),nullable=False),sa.Column("payload",JSON,nullable=False),sa.UniqueConstraint("company_id","vendor_payment_global_id"))
    if "restaurant_vendor_payment_allocation_projections" not in tables:
        op.create_table("restaurant_vendor_payment_allocation_projections",sa.Column("id",sa.BigInteger(),primary_key=True),sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False),sa.Column("vendor_payment_global_id",sa.String(36),nullable=False),sa.Column("allocation_global_id",sa.String(36),nullable=False),sa.Column("purchase_global_id",sa.String(36),nullable=False),sa.Column("allocated_amount",sa.Numeric(18,2),nullable=False),sa.UniqueConstraint("company_id","allocation_global_id"))

def downgrade():
    raise RuntimeError("Immutable Purchase/Payable history is retained")
