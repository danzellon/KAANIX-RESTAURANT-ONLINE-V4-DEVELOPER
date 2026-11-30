"""Per-user restaurant permission overrides.

Revision ID: 0046_user_permission_overrides
Revises: 0045_kitchen_print_queue
"""
from alembic import op
import sqlalchemy as sa

revision="0046_user_permission_overrides"
down_revision="0045_kitchen_print_queue"
branch_labels=None
depends_on=None

def upgrade():
 inspector=sa.inspect(op.get_bind())
 if "permission_overrides" not in {c["name"] for c in inspector.get_columns("cloud_users")}:
  op.add_column("cloud_users",sa.Column("permission_overrides",sa.JSON(),nullable=False,server_default=sa.text("'{}'")))

def downgrade():
 op.drop_column("cloud_users","permission_overrides")
