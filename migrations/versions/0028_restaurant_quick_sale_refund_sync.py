"""Phase 9W Quick Sale refund reporting projection."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision="0028_restaurant_quick_sale_refund_sync"; down_revision="0027_restaurant_quick_sale_void_sync"; branch_labels=None; depends_on=None
JSON=sa.JSON().with_variant(postgresql.JSONB(),"postgresql")
def upgrade():
    if "restaurant_quick_sale_refund_projections" not in set(sa.inspect(op.get_bind()).get_table_names()):
        op.create_table("restaurant_quick_sale_refund_projections",sa.Column("id",sa.BigInteger(),primary_key=True),sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False),sa.Column("refund_global_id",sa.String(36),nullable=False),sa.Column("original_sale_global_id",sa.String(36),nullable=False),sa.Column("related_return_global_id",sa.String(36)),sa.Column("related_void_global_id",sa.String(36)),sa.Column("refund_method",sa.String(12),nullable=False),sa.Column("amount",sa.Numeric(18,2),nullable=False),sa.Column("refunded_at_utc",sa.DateTime(timezone=True),nullable=False),sa.Column("payload",JSON,nullable=False),sa.UniqueConstraint("company_id","refund_global_id"))
def downgrade(): raise RuntimeError("Quick Sale refund history is retained")
