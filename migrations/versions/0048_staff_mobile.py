"""Optional mobile number for restaurant staff accounts.

Revision ID: 0048_staff_mobile
Revises: 0047_purchase_line_pricing
"""
from alembic import op
import sqlalchemy as sa

revision="0048_staff_mobile"
down_revision="0047_purchase_line_pricing"
branch_labels=None
depends_on=None


def upgrade():
    columns={c["name"] for c in sa.inspect(op.get_bind()).get_columns("cloud_users")}
    if "mobile_number" not in columns:
        op.add_column("cloud_users",sa.Column("mobile_number",sa.String(length=40),nullable=False,server_default=""))


def downgrade():
    columns={c["name"] for c in sa.inspect(op.get_bind()).get_columns("cloud_users")}
    if "mobile_number" in columns:
        op.drop_column("cloud_users","mobile_number")
