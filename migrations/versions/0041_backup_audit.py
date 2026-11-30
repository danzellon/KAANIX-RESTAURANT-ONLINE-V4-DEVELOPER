"""Application-managed backup audit trail (credentials stay in deployment env)."""
from alembic import op
from app.database import Base
from app import backup_service  # registers CloudBackupRun metadata

revision="0041_backup_audit"
down_revision="0040_restaurant_operations"
branch_labels=None
depends_on=None

def upgrade():
    Base.metadata.tables["cloud_backup_runs"].create(bind=op.get_bind(),checkfirst=True)

def downgrade():
    raise RuntimeError("Backup audit history is retained")
