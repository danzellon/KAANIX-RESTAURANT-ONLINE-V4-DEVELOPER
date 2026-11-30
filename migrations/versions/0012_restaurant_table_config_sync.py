"""Phase 9D normalized Restaurant table-configuration projection."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0012_restaurant_table_config_sync"
down_revision = "0011_localization_import"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "restaurant_table_config_projections" not in tables:
        op.create_table(
            "restaurant_table_config_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("table_global_id", sa.String(36), nullable=False),
            sa.Column("floor_global_id", sa.String(36), nullable=False),
            sa.Column("table_code", sa.String(100), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("seats", sa.Integer(), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revision_event_id", sa.String(36), nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("company_id", "table_global_id"),
        )
        op.create_index("ix_restaurant_table_config_company", "restaurant_table_config_projections", ["company_id"])
        op.create_index("ix_restaurant_table_config_branch", "restaurant_table_config_projections", ["branch_id"])
        op.create_index("ix_restaurant_table_config_scope", "restaurant_table_config_projections", ["company_id", "branch_id", "is_active", "table_code"])
    if "restaurant_table_config_conflicts" not in tables:
        op.create_table(
            "restaurant_table_config_conflicts",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("table_global_id", sa.String(36), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False, unique=True),
            sa.Column("received_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("current_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("reason", sa.String(80), nullable=False),
            sa.Column("payload", JSON, nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_restaurant_table_config_conflicts_scope", "restaurant_table_config_conflicts", ["company_id", "branch_id", "table_global_id", "id"])


def downgrade():
    raise RuntimeError("Restaurant table configuration sync records are retained; downgrade is intentionally unsupported")
