"""Add the existing local customer email profile field to Phase 9F projection."""
from alembic import op
import sqlalchemy as sa


revision = "0015_restaurant_customer_profile_email"
down_revision = "0014_restaurant_customer_profile_sync"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("restaurant_customer_profile_projections")}
    if "email" not in columns:
        op.add_column("restaurant_customer_profile_projections", sa.Column("email", sa.String(320), nullable=False, server_default=""))


def downgrade():
    raise RuntimeError("Restaurant customer profile sync records are retained; downgrade is intentionally unsupported")
