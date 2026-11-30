"""Phase 9P immutable Restaurant Expense fact history and reporting projection."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0024_restaurant_expense_fact_sync"
down_revision = "0023_restaurant_vendor_profile_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_expense_projections" not in tables:
        op.create_table("restaurant_expense_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("expense_global_id", sa.String(36), nullable=False),
            sa.Column("category", sa.String(160), nullable=False), sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("amount", sa.Numeric(18, 2), nullable=False), sa.Column("payment_method", sa.String(40), nullable=False),
            sa.Column("expense_date", sa.String(32), nullable=False), sa.Column("source_created_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("corrects_expense_global_id", sa.String(36)), sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
            sa.Column("voided_at_utc", sa.DateTime(timezone=True)), sa.Column("void_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("replacement_expense_global_id", sa.String(36)), sa.Column("created_event_id", sa.String(36), nullable=False),
            sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("company_id", "expense_global_id"))
        op.create_index("ix_restaurant_expense_projection_scope", "restaurant_expense_projections", ["company_id", "branch_id", "status", "expense_date"])
    if "restaurant_expense_facts" not in tables:
        op.create_table("restaurant_expense_facts",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False, unique=True), sa.Column("expense_global_id", sa.String(36), nullable=False),
            sa.Column("fact_type", sa.String(40), nullable=False), sa.Column("related_expense_global_id", sa.String(36)),
            sa.Column("occurred_at_utc", sa.DateTime(timezone=True), nullable=False), sa.Column("payload", JSON, nullable=False),
            sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False))
        op.create_index("ix_restaurant_expense_fact_scope", "restaurant_expense_facts", ["company_id", "branch_id", "expense_global_id", "id"])


def downgrade():
    raise RuntimeError("Restaurant Expense fact history is retained; downgrade is intentionally unsupported")
