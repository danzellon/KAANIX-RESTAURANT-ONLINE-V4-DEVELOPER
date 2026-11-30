"""Link financial refunds to immutable sale reversals."""
from alembic import op
import sqlalchemy as sa

revision="0043_split_payment_refunds"
down_revision="0042_payment_allocations"
branch_labels=None
depends_on=None

def upgrade():
    bind=op.get_bind();columns={x["name"] for x in sa.inspect(bind).get_columns("online_financial_refunds")}
    if "reversal_key" in columns:return
    op.add_column("online_financial_refunds",sa.Column("reversal_key",sa.String(length=36),nullable=True))
    if bind.dialect.name!="sqlite":
        op.alter_column("online_financial_refunds","method",type_=sa.String(length=30),existing_type=sa.String(length=20),existing_nullable=False)
        op.create_unique_constraint("uq_online_refund_company_reversal","online_financial_refunds",["company_id","reversal_key"])
    else:
        op.create_index("uq_online_refund_company_reversal","online_financial_refunds",["company_id","reversal_key"],unique=True)

def downgrade():
    raise RuntimeError("Refund and reversal history is retained")
