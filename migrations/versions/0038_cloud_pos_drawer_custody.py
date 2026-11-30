"""Connected browser POS session and cash drawer custody."""
from alembic import op
import sqlalchemy as sa

revision = "0038_cloud_pos_drawer_custody"
down_revision = "0037_restaurant_dine_in_post_settlement_sync"
branch_labels = None
depends_on = None


def upgrade():
    names = set(sa.inspect(op.get_bind()).get_table_names())
    if "cloud_pos_sessions" not in names:
        op.create_table("cloud_pos_sessions",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("cloud_users.id"), nullable=False),
            sa.Column("public_id", sa.String(36), nullable=False),
            sa.Column("status", sa.String(10), nullable=False),
            sa.Column("open_user_id", sa.BigInteger(), sa.ForeignKey("cloud_users.id")),
            sa.Column("opening_cash", sa.Numeric(18, 2), nullable=False),
            sa.Column("expected_cash", sa.Numeric(18, 2), nullable=False),
            sa.Column("counted_cash", sa.Numeric(18, 2)),
            sa.Column("variance", sa.Numeric(18, 2)),
            sa.Column("opened_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("closed_at_utc", sa.DateTime(timezone=True)),
            sa.UniqueConstraint("company_id", "public_id"),
            sa.UniqueConstraint("company_id", "open_user_id"))
        op.create_index("ix_cloud_pos_sessions_company_id", "cloud_pos_sessions", ["company_id"])
        op.create_index("ix_cloud_pos_sessions_branch_id", "cloud_pos_sessions", ["branch_id"])
        op.create_index("ix_cloud_pos_sessions_user_id", "cloud_pos_sessions", ["user_id"])
    if "cloud_drawer_movements" not in names:
        op.create_table("cloud_drawer_movements",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("session_id", sa.BigInteger(), sa.ForeignKey("cloud_pos_sessions.id"), nullable=False),
            sa.Column("public_id", sa.String(36), nullable=False),
            sa.Column("source_key", sa.String(120), nullable=False),
            sa.Column("movement_kind", sa.String(40), nullable=False),
            sa.Column("direction", sa.String(3), nullable=False),
            sa.Column("amount", sa.Numeric(18, 2), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("source_global_id", sa.String(36)),
            sa.Column("recorded_by_user_id", sa.BigInteger(), sa.ForeignKey("cloud_users.id"), nullable=False),
            sa.Column("occurred_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("company_id", "public_id"),
            sa.UniqueConstraint("company_id", "source_key"))
        op.create_index("ix_cloud_drawer_movements_company_id", "cloud_drawer_movements", ["company_id"])
        op.create_index("ix_cloud_drawer_movements_branch_id", "cloud_drawer_movements", ["branch_id"])
        op.create_index("ix_cloud_drawer_movements_session_id", "cloud_drawer_movements", ["session_id"])


def downgrade():
    raise RuntimeError("Immutable connected POS custody history is retained")
