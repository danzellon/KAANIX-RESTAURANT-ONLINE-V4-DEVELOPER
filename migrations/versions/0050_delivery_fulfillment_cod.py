"""Delivery fulfillment, zones, and immutable rider cash custody.

Revision ID: 0050_delivery_fulfillment_cod
Revises: 0049_waiter_delivery_orders
"""
from alembic import op
import sqlalchemy as sa

revision="0050_delivery_fulfillment_cod"
down_revision="0049_waiter_delivery_orders"
branch_labels=None
depends_on=None
PK=sa.Integer().with_variant(sa.BigInteger(),"postgresql")

def upgrade():
    bind=op.get_bind();inspector=sa.inspect(bind)
    if not inspector.has_table("online_delivery_zones"):
        op.create_table("online_delivery_zones",sa.Column("id",PK,primary_key=True),sa.Column("company_id",PK,sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",PK,sa.ForeignKey("branches.id"),nullable=False),sa.Column("name",sa.String(160),nullable=False),sa.Column("fee",sa.Numeric(18,2),nullable=False,server_default="0"),sa.Column("is_active",sa.Boolean(),nullable=False,server_default=sa.true()),sa.Column("created_at_utc",sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint("branch_id","name"))
        op.create_index("ix_online_delivery_zones_company_id","online_delivery_zones",["company_id"]);op.create_index("ix_online_delivery_zones_branch_id","online_delivery_zones",["branch_id"])
    columns={c["name"] for c in inspector.get_columns("online_dine_orders")}
    additions=(("fulfillment_status",sa.String(30),False,"PENDING"),("payment_status",sa.String(30),False,"UNPAID"),("delivery_zone_id",PK,True,None),("delivery_zone_name",sa.String(160),False,""),("delivery_charge",sa.Numeric(18,2),False,"0"),("scheduled_for_utc",sa.DateTime(timezone=True),True,None))
    with op.batch_alter_table("online_dine_orders") as batch:
        for name,kind,nullable,default in additions:
            if name not in columns:batch.add_column(sa.Column(name,kind,nullable=nullable,server_default=default))
        if "delivery_zone_id" not in columns:batch.create_foreign_key("fk_online_dine_orders_delivery_zone","online_delivery_zones",["delivery_zone_id"],["id"])
    if "delivery_zone_id" not in columns:op.create_index("ix_online_dine_orders_delivery_zone_id","online_dine_orders",["delivery_zone_id"])
    if not inspector.has_table("online_rider_cash_events"):
        op.create_table("online_rider_cash_events",sa.Column("id",PK,primary_key=True),sa.Column("company_id",PK,sa.ForeignKey("companies.id"),nullable=False),sa.Column("branch_id",PK,sa.ForeignKey("branches.id"),nullable=False),sa.Column("rider_user_id",PK,sa.ForeignKey("cloud_users.id"),nullable=False),sa.Column("order_id",PK,sa.ForeignKey("online_dine_orders.id")),sa.Column("session_id",PK,sa.ForeignKey("cloud_pos_sessions.id")),sa.Column("public_id",sa.String(36),nullable=False),sa.Column("command_id",sa.String(100),nullable=False),sa.Column("event_type",sa.String(20),nullable=False),sa.Column("amount",sa.Numeric(18,2),nullable=False),sa.Column("reference",sa.String(120),nullable=False,server_default=""),sa.Column("notes",sa.String(500),nullable=False,server_default=""),sa.Column("recorded_by_user_id",PK,sa.ForeignKey("cloud_users.id"),nullable=False),sa.Column("created_at_utc",sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint("company_id","public_id"),sa.UniqueConstraint("company_id","command_id"))
        for name,column in (("ix_online_rider_cash_events_company_id","company_id"),("ix_online_rider_cash_events_branch_id","branch_id"),("ix_online_rider_cash_events_rider_user_id","rider_user_id"),("ix_online_rider_cash_events_order_id","order_id"),("ix_online_rider_cash_events_session_id","session_id")):op.create_index(name,"online_rider_cash_events",[column])

def downgrade():
    raise RuntimeError("Delivery fulfillment and rider custody history is retained")
