"""Connected Restaurant Recipe/BOM, production and warehouse operations."""
from alembic import op
import sqlalchemy as sa
from app.database import Base
from app import restaurant_operations  # register the frozen 0040 tables

revision = "0040_restaurant_operations"
down_revision = "0039_connected_restaurant_transactions"
branch_labels = None
depends_on = None

TABLES = ("online_recipe_versions", "online_recipe_version_ingredients", "online_inventory_operations")

def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("stock_movements")}
    indexes = {index["name"] for index in inspector.get_indexes("stock_movements")}
    with op.batch_alter_table("stock_movements") as batch:
        if "warehouse_global_id" not in columns:
            batch.add_column(sa.Column("warehouse_global_id", sa.String(36), nullable=True))
        if "ix_stock_movements_warehouse_global_id" not in indexes:
            batch.create_index("ix_stock_movements_warehouse_global_id", ["warehouse_global_id"])
    for name in TABLES:
        Base.metadata.tables[name].create(bind=bind, checkfirst=True)

def downgrade():
    raise RuntimeError("Immutable Restaurant operational history is retained")
