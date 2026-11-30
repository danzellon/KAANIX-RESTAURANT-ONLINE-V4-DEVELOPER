"""Restaurant order line discounts for unified New Order.

Revision ID: 0051_restaurant_line_discounts
Revises: 0050_delivery_fulfillment_cod
"""
from alembic import op
import sqlalchemy as sa

revision="0051_restaurant_line_discounts"
down_revision="0050_delivery_fulfillment_cod"
branch_labels=None
depends_on=None

def upgrade():
    columns={c["name"] for c in sa.inspect(op.get_bind()).get_columns("online_dine_order_lines")}
    with op.batch_alter_table("online_dine_order_lines") as batch:
        if "discount_type" not in columns:batch.add_column(sa.Column("discount_type",sa.String(20),nullable=False,server_default="NONE"))
        if "discount_value" not in columns:batch.add_column(sa.Column("discount_value",sa.Numeric(18,2),nullable=False,server_default="0"))
        if "discount_amount" not in columns:batch.add_column(sa.Column("discount_amount",sa.Numeric(18,2),nullable=False,server_default="0"))

def downgrade():
    raise RuntimeError("Historical Restaurant line discounts are retained")
