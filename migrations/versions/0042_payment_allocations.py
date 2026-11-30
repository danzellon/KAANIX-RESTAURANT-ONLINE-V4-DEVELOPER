"""Immutable connected payment allocations; historical single-method rows remain unchanged."""
from alembic import op
from app.database import Base
from app.models import CloudPaymentAllocation

revision="0042_payment_allocations"
down_revision="0041_backup_audit"
branch_labels=None
depends_on=None

def upgrade():
    CloudPaymentAllocation.__table__.create(bind=op.get_bind(),checkfirst=True)

def downgrade():
    raise RuntimeError("Payment allocation history is retained")
