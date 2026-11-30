"""Authoritative connected Restaurant Dine-In, KDS, settlement and refunds."""
from alembic import op
from app.database import Base
from app import connected_restaurant  # registers the frozen 0039 table set

revision = "0039_connected_restaurant_transactions"
down_revision = "0038_cloud_pos_drawer_custody"
branch_labels = None
depends_on = None

TABLES = (
 "online_restaurant_floors","online_restaurant_tables","online_dine_orders",
 "online_dine_order_lines","online_dine_placements","online_dine_placement_lines",
 "online_kitchen_tickets","online_kitchen_ticket_lines","online_dine_bills",
 "online_dine_payments","online_dine_settlements","online_dine_cancellations",
 "online_financial_refunds","online_restaurant_commands",
)

def upgrade():
    bind=op.get_bind()
    for name in TABLES:Base.metadata.tables[name].create(bind=bind,checkfirst=True)

def downgrade():
    raise RuntimeError("Immutable connected Restaurant transaction history is retained")
