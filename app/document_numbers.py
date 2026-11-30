"""Atomic human-readable numbers layered over immutable internal identifiers."""
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .models import DocumentSequence


def next_document_number(session, company_id, branch_id, document_type, prefix=""):
    kind=str(document_type).strip().upper()[:40]
    values={"company_id":int(company_id),"branch_id":int(branch_id),"document_type":kind,"last_value":1}
    dialect=session.get_bind().dialect.name
    insert=postgres_insert(DocumentSequence) if dialect=="postgresql" else sqlite_insert(DocumentSequence)
    statement=insert.values(**values).on_conflict_do_update(
        index_elements=["company_id","branch_id","document_type"],
        set_={"last_value":DocumentSequence.last_value+1}).returning(DocumentSequence.last_value)
    value=int(session.execute(statement).scalar_one())
    return f"{prefix}{value:04d}"
