"""Purchase line FOC, sale-price preview and discount.

Revision ID: 0047_purchase_line_pricing
Revises: 0046_user_permission_overrides
"""
from alembic import op
import sqlalchemy as sa

revision="0047_purchase_line_pricing"
down_revision="0046_user_permission_overrides"
branch_labels=None
depends_on=None

def upgrade():
    columns={c["name"] for c in sa.inspect(op.get_bind()).get_columns("cloud_purchase_draft_lines")}
    additions=(
        ("foc_quantity",sa.Numeric(18,4),"0"),
        ("sale_price",sa.Numeric(18,2),"0"),
        ("discount_percent",sa.Numeric(7,4),"0"),
        ("update_sale_price",sa.Boolean(),sa.false()),
    )
    for name,kind,default in additions:
        if name not in columns:
            op.add_column("cloud_purchase_draft_lines",sa.Column(name,kind,nullable=False,server_default=default))

def downgrade():
    columns={c["name"] for c in sa.inspect(op.get_bind()).get_columns("cloud_purchase_draft_lines")}
    for name in ("update_sale_price","discount_percent","sale_price","foc_quantity"):
        if name in columns:op.drop_column("cloud_purchase_draft_lines",name)
