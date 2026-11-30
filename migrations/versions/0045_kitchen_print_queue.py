"""Durable branch-scoped kitchen print queue.

Revision ID: 0045_kitchen_print_queue
Revises: 0044_document_sequences
"""
from alembic import op
import sqlalchemy as sa

revision="0045_kitchen_print_queue"
down_revision="0044_document_sequences"
branch_labels=None
depends_on=None

PK=sa.Integer().with_variant(sa.BigInteger(),"postgresql")

def upgrade():
    inspector=sa.inspect(op.get_bind())
    existing={name for name in ("kitchen_printers","kitchen_print_jobs","kitchen_print_audits") if inspector.has_table(name)}
    # Migration 0001 intentionally creates current Base.metadata on fresh installs.
    # Existing installations reach this revision without these tables.
    if len(existing)==3:return
    if existing:raise RuntimeError("Incomplete kitchen print queue schema: "+", ".join(sorted(existing)))
    op.create_table("kitchen_printers",
        sa.Column("id",PK,primary_key=True),sa.Column("company_id",PK,sa.ForeignKey("companies.id"),nullable=False),
        sa.Column("branch_id",PK,sa.ForeignKey("branches.id"),nullable=False),sa.Column("name",sa.String(160),nullable=False),
        sa.Column("token_hash",sa.String(64),nullable=False),sa.Column("paper_width",sa.Integer(),nullable=False,server_default="80"),
        sa.Column("auto_print",sa.Boolean(),nullable=False,server_default=sa.true()),sa.Column("is_active",sa.Boolean(),nullable=False,server_default=sa.true()),
        sa.Column("last_seen_at_utc",sa.DateTime(timezone=True)),sa.Column("created_at_utc",sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint("company_id","branch_id"),sa.UniqueConstraint("token_hash"))
    op.create_index("ix_kitchen_printers_company_id","kitchen_printers",["company_id"]);op.create_index("ix_kitchen_printers_branch_id","kitchen_printers",["branch_id"])
    op.create_table("kitchen_print_jobs",
        sa.Column("id",PK,primary_key=True),sa.Column("company_id",PK,sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",PK,sa.ForeignKey("branches.id"),nullable=False),
        sa.Column("printer_id",PK,sa.ForeignKey("kitchen_printers.id")),sa.Column("ticket_id",PK,sa.ForeignKey("online_kitchen_tickets.id")),
        sa.Column("public_id",sa.String(36),nullable=False),sa.Column("status",sa.String(30),nullable=False),sa.Column("job_kind",sa.String(20),nullable=False),sa.Column("payload_json",sa.Text(),nullable=False),sa.Column("claim_token_hash",sa.String(64)),
        sa.Column("claimed_at_utc",sa.DateTime(timezone=True)),sa.Column("claim_expires_at_utc",sa.DateTime(timezone=True)),sa.Column("handed_to_spooler_at_utc",sa.DateTime(timezone=True)),
        sa.Column("attempt_count",sa.Integer(),nullable=False,server_default="0"),sa.Column("last_error",sa.String(1000),nullable=False,server_default=""),
        sa.Column("is_reprint",sa.Boolean(),nullable=False,server_default=sa.false()),sa.Column("reprint_of_job_id",PK,sa.ForeignKey("kitchen_print_jobs.id")),
        sa.Column("created_at_utc",sa.DateTime(timezone=True),nullable=False),sa.Column("updated_at_utc",sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint("public_id"))
    for name,column in (("ix_kitchen_print_jobs_company_id","company_id"),("ix_kitchen_print_jobs_branch_id","branch_id"),("ix_kitchen_print_jobs_printer_id","printer_id"),("ix_kitchen_print_jobs_ticket_id","ticket_id"),("ix_kitchen_print_jobs_status","status")):op.create_index(name,"kitchen_print_jobs",[column])
    op.create_table("kitchen_print_audits",
        sa.Column("id",PK,primary_key=True),sa.Column("company_id",PK,sa.ForeignKey("companies.id"),nullable=False),sa.Column("job_id",PK,sa.ForeignKey("kitchen_print_jobs.id"),nullable=False),
        sa.Column("action",sa.String(40),nullable=False),sa.Column("actor",sa.String(160),nullable=False),sa.Column("detail",sa.String(1000),nullable=False,server_default=""),sa.Column("created_at_utc",sa.DateTime(timezone=True),nullable=False))
    op.create_index("ix_kitchen_print_audits_company_id","kitchen_print_audits",["company_id"]);op.create_index("ix_kitchen_print_audits_job_id","kitchen_print_audits",["job_id"])

def downgrade():
    raise RuntimeError("Kitchen print delivery audit is retained")
