"""Phase 9J normalized Restaurant Recipe/BOM configuration only."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0019_restaurant_recipe_config_sync"
down_revision = "0018_restaurant_uom_conversion_sync"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "restaurant_recipe_config_projections" not in tables:
        op.create_table("restaurant_recipe_config_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("recipe_global_id", sa.String(36), nullable=False), sa.Column("name", sa.String(250), nullable=False),
            sa.Column("finished_product_global_id", sa.String(36), nullable=False), sa.Column("yield_quantity", sa.String(64), nullable=False),
            sa.Column("yield_uom_global_id", sa.String(36), nullable=False), sa.Column("mode", sa.String(40), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False), sa.Column("revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revision_event_id", sa.String(36), nullable=False), sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("company_id", "recipe_global_id"))
        op.create_index("ix_restaurant_recipe_config_scope", "restaurant_recipe_config_projections", ["company_id", "branch_id", "is_active", "finished_product_global_id"])
    if "restaurant_recipe_config_ingredient_projections" not in tables:
        op.create_table("restaurant_recipe_config_ingredient_projections",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("recipe_projection_id", sa.BigInteger(), sa.ForeignKey("restaurant_recipe_config_projections.id"), nullable=False),
            sa.Column("sequence", sa.Integer(), nullable=False), sa.Column("product_global_id", sa.String(36), nullable=False),
            sa.Column("quantity", sa.String(64), nullable=False), sa.Column("uom_global_id", sa.String(36), nullable=False),
            sa.UniqueConstraint("recipe_projection_id", "sequence"))
        op.create_index("ix_restaurant_recipe_config_ingredient_parent", "restaurant_recipe_config_ingredient_projections", ["recipe_projection_id", "sequence"])
    if "restaurant_recipe_config_conflicts" not in tables:
        op.create_table("restaurant_recipe_config_conflicts",
            sa.Column("id", sa.BigInteger(), primary_key=True), sa.Column("company_id", sa.BigInteger(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("branch_id", sa.BigInteger(), sa.ForeignKey("branches.id"), nullable=False), sa.Column("recipe_global_id", sa.String(36), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False, unique=True), sa.Column("received_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("current_revision_updated_at_utc", sa.DateTime(timezone=True), nullable=False), sa.Column("reason", sa.String(80), nullable=False),
            sa.Column("payload", JSON, nullable=False), sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False))
        op.create_index("ix_restaurant_recipe_config_conflicts_scope", "restaurant_recipe_config_conflicts", ["company_id", "branch_id", "recipe_global_id", "id"])


def downgrade():
    raise RuntimeError("Restaurant Recipe/BOM sync records are retained; downgrade is intentionally unsupported")
