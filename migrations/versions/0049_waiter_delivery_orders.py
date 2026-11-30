"""Waiter attribution and minimal fully-paid delivery orders.

Revision ID: 0049_waiter_delivery_orders
Revises: 0048_staff_mobile
"""
from alembic import op
import sqlalchemy as sa

revision="0049_waiter_delivery_orders"
down_revision="0048_staff_mobile"
branch_labels=None
depends_on=None


def upgrade():
    bind=op.get_bind();columns={c["name"] for c in sa.inspect(bind).get_columns("online_dine_orders")}
    additions=(
        ("order_type",sa.String(20),False,"DINE_IN"),("customer_name",sa.String(160),False,""),
        ("customer_mobile",sa.String(40),False,""),("delivery_address",sa.String(500),False,""),
        ("waiter_user_id",sa.BigInteger(),True,None),("waiter_name",sa.String(160),False,""),
        ("rider_user_id",sa.BigInteger(),True,None),("rider_name",sa.String(160),False,""),
        ("rider_mobile",sa.String(40),False,""),
    )
    with op.batch_alter_table("online_dine_orders") as batch:
        for name,kind,nullable,default in additions:
            if name not in columns:batch.add_column(sa.Column(name,kind,nullable=nullable,server_default=default))
        batch.alter_column("table_id",existing_type=sa.BigInteger(),nullable=True)
        if "waiter_user_id" not in columns:batch.create_foreign_key("fk_online_dine_orders_waiter_user","cloud_users",["waiter_user_id"],["id"])
        if "rider_user_id" not in columns:batch.create_foreign_key("fk_online_dine_orders_rider_user","cloud_users",["rider_user_id"],["id"])
    indexes={x["name"] for x in sa.inspect(bind).get_indexes("online_dine_orders")}
    if "ix_online_dine_orders_waiter_user_id" not in indexes:op.create_index("ix_online_dine_orders_waiter_user_id","online_dine_orders",["waiter_user_id"])
    if "ix_online_dine_orders_rider_user_id" not in indexes:op.create_index("ix_online_dine_orders_rider_user_id","online_dine_orders",["rider_user_id"])


def downgrade():
    bind=op.get_bind();indexes={x["name"] for x in sa.inspect(bind).get_indexes("online_dine_orders")}
    for name in ("ix_online_dine_orders_rider_user_id","ix_online_dine_orders_waiter_user_id"):
        if name in indexes:op.drop_index(name,table_name="online_dine_orders")
    columns={c["name"] for c in sa.inspect(bind).get_columns("online_dine_orders")}
    with op.batch_alter_table("online_dine_orders") as batch:
        batch.alter_column("table_id",existing_type=sa.BigInteger(),nullable=False)
        if "rider_user_id" in columns:batch.drop_constraint("fk_online_dine_orders_rider_user",type_="foreignkey")
        if "waiter_user_id" in columns:batch.drop_constraint("fk_online_dine_orders_waiter_user",type_="foreignkey")
        for name in ("rider_mobile","rider_name","rider_user_id","waiter_name","waiter_user_id","delivery_address","customer_mobile","customer_name","order_type"):
            if name in columns:batch.drop_column(name)
