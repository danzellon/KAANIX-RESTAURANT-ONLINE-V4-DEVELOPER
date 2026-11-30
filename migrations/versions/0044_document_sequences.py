"""Atomic human-readable document sequences.

Revision ID: 0044_document_sequences
Revises: 0043_split_payment_refunds
"""
from alembic import op
import sqlalchemy as sa

revision="0044_document_sequences"
down_revision="0043_split_payment_refunds"
branch_labels=None
depends_on=None


def upgrade():
    inspector=sa.inspect(op.get_bind())
    if not inspector.has_table("document_sequences"):
        op.create_table("document_sequences",
            sa.Column("id",sa.Integer().with_variant(sa.BigInteger(),"postgresql"),primary_key=True),
            sa.Column("company_id",sa.BigInteger(),sa.ForeignKey("companies.id"),nullable=False),
            sa.Column("branch_id",sa.BigInteger(),sa.ForeignKey("branches.id"),nullable=False),
            sa.Column("document_type",sa.String(40),nullable=False),
            sa.Column("last_value",sa.BigInteger(),nullable=False),
            sa.UniqueConstraint("company_id","branch_id","document_type"))
        op.create_index("ix_document_sequences_company_id","document_sequences",["company_id"])
        op.create_index("ix_document_sequences_branch_id","document_sequences",["branch_id"])
    if inspector.has_table("cloud_pos_sessions") and "display_number" not in {column["name"] for column in inspector.get_columns("cloud_pos_sessions")}:
        op.add_column("cloud_pos_sessions",sa.Column("display_number",sa.String(40),nullable=True))
    for table in ("customer_ledger_entries","vendor_ledger_entries"):
        if inspector.has_table(table) and "display_number" not in {column["name"] for column in inspector.get_columns(table)}:
            op.add_column(table,sa.Column("display_number",sa.String(40),nullable=True))


def downgrade():
    raise RuntimeError("Issued document number sequences are retained")
