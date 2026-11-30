"""Authoritative connected Restaurant Dine-In, KDS, settlement and refund domain."""
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
import uuid
from zoneinfo import ZoneInfo
from .permissions import has_permission

from flask import abort, flash, g, jsonify, redirect, render_template, request, url_for
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, and_, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import (Branch, CloudDrawerMovement, CloudPaymentAllocation, CloudPosSession, CloudUser, CloudUserBranch, CompanySettings, CustomerLedgerEntry,
                     FinancialProjection, MasterProjection, RestaurantRecipeConfigIngredientProjection,
                      RestaurantRecipeConfigProjection, RestaurantProductProfileProjection, ReturnDocument, StockMovement, now_utc)
from .payment_methods import configured_methods, configured_refund_methods, validate_allocations
from .discounts import calculate_discount, configured_discount_presets
from .document_numbers import next_document_number
from .kitchen_printing import enqueue_kot
from .taxes import calculate_tax

PK = Integer().with_variant(__import__('sqlalchemy').BigInteger(), 'postgresql')
MONEY = Decimal("0.01"); QTY = Decimal("0.000001")


class OnlineRestaurantFloor(Base):
    __tablename__="online_restaurant_floors"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);branch_id:Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);name:Mapped[str]=mapped_column(String(100),nullable=False);sort_order:Mapped[int]=mapped_column(Integer,nullable=False,default=0);is_active:Mapped[bool]=mapped_column(Boolean,nullable=False,default=True)
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("branch_id","name"))
class OnlineRestaurantTable(Base):
    __tablename__="online_restaurant_tables"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);branch_id:Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True);floor_id:Mapped[int]=mapped_column(ForeignKey("online_restaurant_floors.id"),nullable=False,index=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);code:Mapped[str]=mapped_column(String(30),nullable=False);name:Mapped[str]=mapped_column(String(100),nullable=False);seats:Mapped[int]=mapped_column(Integer,nullable=False,default=4);is_active:Mapped[bool]=mapped_column(Boolean,nullable=False,default=True)
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("floor_id","code"))
class OnlineDineOrder(Base):
    __tablename__="online_dine_orders"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);branch_id:Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);order_number:Mapped[str]=mapped_column(String(80),nullable=False);order_type:Mapped[str]=mapped_column(String(20),nullable=False,default="DINE_IN");table_id:Mapped[int|None]=mapped_column(ForeignKey("online_restaurant_tables.id"),nullable=True,index=True);customer_global_id:Mapped[str|None]=mapped_column(String(36));customer_name:Mapped[str]=mapped_column(String(160),nullable=False,default="");customer_mobile:Mapped[str]=mapped_column(String(40),nullable=False,default="");delivery_address:Mapped[str]=mapped_column(String(500),nullable=False,default="");waiter_user_id:Mapped[int|None]=mapped_column(ForeignKey("cloud_users.id"),nullable=True,index=True);waiter_name:Mapped[str]=mapped_column(String(160),nullable=False,default="");rider_user_id:Mapped[int|None]=mapped_column(ForeignKey("cloud_users.id"),nullable=True,index=True);rider_name:Mapped[str]=mapped_column(String(160),nullable=False,default="");rider_mobile:Mapped[str]=mapped_column(String(40),nullable=False,default="");opened_by_user_id:Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False);guest_count:Mapped[int]=mapped_column(Integer,nullable=False,default=1);status:Mapped[str]=mapped_column(String(30),nullable=False,default="OPEN");notes:Mapped[str]=mapped_column(Text,nullable=False,default="");version:Mapped[int]=mapped_column(Integer,nullable=False,default=1);opened_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc);closed_at_utc:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    fulfillment_status:Mapped[str]=mapped_column(String(30),nullable=False,default="PENDING");payment_status:Mapped[str]=mapped_column(String(30),nullable=False,default="UNPAID");delivery_zone_id:Mapped[int|None]=mapped_column(ForeignKey("online_delivery_zones.id"),nullable=True,index=True);delivery_zone_name:Mapped[str]=mapped_column(String(160),nullable=False,default="");delivery_charge:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False,default=0);scheduled_for_utc:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("company_id","order_number"))
class OnlineDineOrderLine(Base):
    __tablename__="online_dine_order_lines"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);order_id:Mapped[int]=mapped_column(ForeignKey("online_dine_orders.id"),nullable=False,index=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);product_global_id:Mapped[str]=mapped_column(String(36),nullable=False);product_name:Mapped[str]=mapped_column(String(250),nullable=False);quantity:Mapped[Decimal]=mapped_column(Numeric(18,6),nullable=False);placed_quantity:Mapped[Decimal]=mapped_column(Numeric(18,6),nullable=False,default=0);cancelled_quantity:Mapped[Decimal]=mapped_column(Numeric(18,6),nullable=False,default=0);unit_price:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False);discount_type:Mapped[str]=mapped_column(String(20),nullable=False,default="NONE");discount_value:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False,default=0);discount_amount:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False,default=0);inventory_mode:Mapped[str]=mapped_column(String(30),nullable=False);is_kitchen_item:Mapped[bool]=mapped_column(Boolean,nullable=False,default=False);notes:Mapped[str]=mapped_column(String(500),nullable=False,default="")
    __table_args__=(UniqueConstraint("company_id","public_id"),)
class OnlineDinePlacement(Base):
    __tablename__="online_dine_placements"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);order_id:Mapped[int]=mapped_column(ForeignKey("online_dine_orders.id"),nullable=False,index=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);command_id:Mapped[str]=mapped_column(String(100),nullable=False);placement_number:Mapped[int]=mapped_column(Integer,nullable=False);placed_by_user_id:Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False);handled_offline:Mapped[bool]=mapped_column(Boolean,nullable=False,default=False);placed_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","command_id"),UniqueConstraint("order_id","placement_number"))
class OnlineDinePlacementLine(Base):
    __tablename__="online_dine_placement_lines"
    id:Mapped[int]=mapped_column(PK,primary_key=True);placement_id:Mapped[int]=mapped_column(ForeignKey("online_dine_placements.id"),nullable=False,index=True);order_line_id:Mapped[int]=mapped_column(ForeignKey("online_dine_order_lines.id"),nullable=False);quantity:Mapped[Decimal]=mapped_column(Numeric(18,6),nullable=False)
    __table_args__=(UniqueConstraint("placement_id","order_line_id"),)
class OnlineKitchenTicket(Base):
    __tablename__="online_kitchen_tickets"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);branch_id:Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True);order_id:Mapped[int]=mapped_column(ForeignKey("online_dine_orders.id"),nullable=False,index=True);placement_id:Mapped[int]=mapped_column(ForeignKey("online_dine_placements.id"),nullable=False,unique=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);ticket_number:Mapped[str]=mapped_column(String(80),nullable=False);status:Mapped[str]=mapped_column(String(30),nullable=False,default="NEW");handled_offline:Mapped[bool]=mapped_column(Boolean,nullable=False,default=False);alert_kitchen:Mapped[bool]=mapped_column(Boolean,nullable=False,default=True);created_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc);updated_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("company_id","ticket_number"))
class OnlineKitchenTicketLine(Base):
    __tablename__="online_kitchen_ticket_lines"
    id:Mapped[int]=mapped_column(PK,primary_key=True);ticket_id:Mapped[int]=mapped_column(ForeignKey("online_kitchen_tickets.id"),nullable=False,index=True);order_line_id:Mapped[int]=mapped_column(ForeignKey("online_dine_order_lines.id"),nullable=False);product_name:Mapped[str]=mapped_column(String(250),nullable=False);quantity:Mapped[Decimal]=mapped_column(Numeric(18,6),nullable=False);cancelled_quantity:Mapped[Decimal]=mapped_column(Numeric(18,6),nullable=False,default=0);status:Mapped[str]=mapped_column(String(30),nullable=False,default="NEW");notes:Mapped[str]=mapped_column(String(500),nullable=False,default="")
class OnlineDineBill(Base):
    __tablename__="online_dine_bills"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);branch_id:Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True);order_id:Mapped[int]=mapped_column(ForeignKey("online_dine_orders.id"),nullable=False,unique=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);bill_number:Mapped[str]=mapped_column(String(80),nullable=False);subtotal:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False);discount:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False,default=0);tax:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False,default=0);total:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False);paid_amount:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False,default=0);status:Mapped[str]=mapped_column(String(30),nullable=False,default="OPEN");issued_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("company_id","bill_number"))
class OnlineDinePayment(Base):
    __tablename__="online_dine_payments"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);branch_id:Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False);bill_id:Mapped[int]=mapped_column(ForeignKey("online_dine_bills.id"),nullable=False,index=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);command_id:Mapped[str]=mapped_column(String(100),nullable=False);method:Mapped[str]=mapped_column(String(30),nullable=False);amount:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False);reference:Mapped[str]=mapped_column(String(120),nullable=False,default="");created_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("company_id","command_id"))
class OnlineDineSettlement(Base):
    __tablename__="online_dine_settlements"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);order_id:Mapped[int]=mapped_column(ForeignKey("online_dine_orders.id"),nullable=False,unique=True);bill_id:Mapped[int]=mapped_column(ForeignKey("online_dine_bills.id"),nullable=False,unique=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);command_id:Mapped[str]=mapped_column(String(100),nullable=False);settled_by_user_id:Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False);settled_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("company_id","command_id"))
class OnlineDineCancellation(Base):
    __tablename__="online_dine_cancellations"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);order_id:Mapped[int]=mapped_column(ForeignKey("online_dine_orders.id"),nullable=False,index=True);order_line_id:Mapped[int]=mapped_column(ForeignKey("online_dine_order_lines.id"),nullable=False);public_id:Mapped[str]=mapped_column(String(36),nullable=False);command_id:Mapped[str]=mapped_column(String(100),nullable=False);quantity:Mapped[Decimal]=mapped_column(Numeric(18,6),nullable=False);disposition:Mapped[str]=mapped_column(String(30),nullable=False);preparation_state:Mapped[str]=mapped_column(String(30),nullable=False);reason:Mapped[str]=mapped_column(Text,nullable=False);created_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("company_id","command_id"))
class OnlineFinancialRefund(Base):
    __tablename__="online_financial_refunds"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);branch_id:Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);command_id:Mapped[str]=mapped_column(String(100),nullable=False);source_type:Mapped[str]=mapped_column(String(30),nullable=False);source_global_id:Mapped[str]=mapped_column(String(36),nullable=False,index=True);reversal_key:Mapped[str|None]=mapped_column(String(36),nullable=True);method:Mapped[str]=mapped_column(String(30),nullable=False);amount:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False);reference:Mapped[str]=mapped_column(String(120),nullable=False,default="");reason:Mapped[str]=mapped_column(Text,nullable=False);created_by_user_id:Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False);created_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("company_id","command_id"),UniqueConstraint("company_id","reversal_key"))
class OnlineRestaurantCommand(Base):
    __tablename__="online_restaurant_commands"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);command_id:Mapped[str]=mapped_column(String(100),nullable=False);command_type:Mapped[str]=mapped_column(String(40),nullable=False);aggregate_public_id:Mapped[str]=mapped_column(String(36),nullable=False);result:Mapped[str]=mapped_column(String(80),nullable=False,default="");created_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","command_id"),)

class OnlineDeliveryZone(Base):
    __tablename__="online_delivery_zones"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);branch_id:Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True);name:Mapped[str]=mapped_column(String(160),nullable=False);fee:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False,default=0);is_active:Mapped[bool]=mapped_column(Boolean,nullable=False,default=True);created_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("branch_id","name"),)

class OnlineRiderCashEvent(Base):
    """Immutable rider custody ledger; COLLECTION increases custody, HANDOVER reduces it."""
    __tablename__="online_rider_cash_events"
    id:Mapped[int]=mapped_column(PK,primary_key=True);company_id:Mapped[int]=mapped_column(ForeignKey("companies.id"),nullable=False,index=True);branch_id:Mapped[int]=mapped_column(ForeignKey("branches.id"),nullable=False,index=True);rider_user_id:Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False,index=True);order_id:Mapped[int|None]=mapped_column(ForeignKey("online_dine_orders.id"),nullable=True,index=True);session_id:Mapped[int|None]=mapped_column(ForeignKey("cloud_pos_sessions.id"),nullable=True,index=True);public_id:Mapped[str]=mapped_column(String(36),nullable=False);command_id:Mapped[str]=mapped_column(String(100),nullable=False);event_type:Mapped[str]=mapped_column(String(20),nullable=False);amount:Mapped[Decimal]=mapped_column(Numeric(18,2),nullable=False);reference:Mapped[str]=mapped_column(String(120),nullable=False,default="");notes:Mapped[str]=mapped_column(String(500),nullable=False,default="");recorded_by_user_id:Mapped[int]=mapped_column(ForeignKey("cloud_users.id"),nullable=False);created_at_utc:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False,default=now_utc)
    __table_args__=(UniqueConstraint("company_id","public_id"),UniqueConstraint("company_id","command_id"))

def _number(value,label,quantum=QTY,positive=True):
    try:n=Decimal(str(value)).quantize(quantum,rounding=ROUND_HALF_UP)
    except (InvalidOperation,TypeError,ValueError):raise ValueError("Invalid "+label)
    if not n.is_finite() or (positive and n<=0) or (not positive and n<0):raise ValueError("Invalid "+label)
    return n
def _menu_quantity(value,label="quantity"):
    """Restaurant menu portions are whole units; stock and recipe measures stay decimal."""
    n=_number(value,label)
    if n != n.to_integral_value():raise ValueError(label.title()+" must be a whole number")
    return n
def _uuid(value,label="command identity"):
    try:return str(uuid.UUID(str(value)))
    except (ValueError,TypeError,AttributeError):raise ValueError("Valid "+label+" required")
def _product(session,company,gid,lock=False):
    q=select(MasterProjection).where(MasterProjection.company_id==company,MasterProjection.entity_type=="PRODUCT",MasterProjection.global_id==gid,MasterProjection.is_active.is_(True));row=session.scalar(q.with_for_update() if lock else q)
    if not row:raise ValueError("Product is not available")
    return row
def _stock(session,company,branch,gid):
    return Decimal(str(session.scalar(select(func.coalesce(func.sum(StockMovement.quantity_delta),0)).where(StockMovement.company_id==company,StockMovement.branch_id==branch,StockMovement.product_global_id==gid))))
def _configured_bool(value):
     if isinstance(value,bool):return value
     if isinstance(value,str):return value.strip().lower() in {"1","true","yes","on"}
     return bool(value)
def _restaurant_product_profile(session,company,branch,gid):
     return session.scalar(select(RestaurantProductProfileProjection).where(RestaurantProductProfileProjection.company_id==company,RestaurantProductProfileProjection.branch_id==branch,RestaurantProductProfileProjection.product_global_id==gid,RestaurantProductProfileProjection.is_active.is_(True)))
def _restaurant_product_configuration(product,profile=None):
     """Resolve current product attributes first, with the legacy restaurant profile as a fallback.

     A made-to-order line is always kitchen work: it consumes its recipe at placement and
     must produce a KDS ticket even if an older record predates the kitchen checkbox.
     Standard and batch-produced products remain kitchen work only when explicitly marked.
     """
     attributes=product.attributes or {}
     mode=str(attributes.get("inventory_mode") or (profile.inventory_mode if profile else "STANDARD") or "STANDARD").upper()
     kitchen=_configured_bool(attributes["is_kitchen_item"]) if "is_kitchen_item" in attributes else bool(profile and profile.is_kitchen_item)
     return mode,(kitchen or mode=="MADE_TO_ORDER")

def register_connected_restaurant_routes(app,db,branch_ids,login_required):
 def kds_snapshot(view):
  status_filter=OnlineKitchenTicket.status=="COMPLETED" if view=="completed" else OnlineKitchenTicket.status.in_(["NEW","PREPARING","READY"])
  sort_order=OnlineKitchenTicket.created_at_utc.desc() if view=="completed" else OnlineKitchenTicket.created_at_utc.asc()
  tickets=db().scalars(select(OnlineKitchenTicket).where(OnlineKitchenTicket.company_id==g.web_user.company_id,OnlineKitchenTicket.branch_id.in_(branch_ids(g.web_user)),status_filter).order_by(sort_order).limit(200)).all()
  lines=db().scalars(select(OnlineKitchenTicketLine).where(OnlineKitchenTicketLine.ticket_id.in_([x.id for x in tickets] or [-1])).order_by(OnlineKitchenTicketLine.id)).all();grouped={};[grouped.setdefault(x.ticket_id,[]).append(x) for x in lines]
  orders={x.id:x for x in db().scalars(select(OnlineDineOrder).where(OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.id.in_([x.order_id for x in tickets] or [-1]))).all()}
  signature="|".join(f"{x.id}:{x.status}:{x.updated_at_utc.isoformat()}" for x in tickets)
  return tickets,grouped,orders,signature
 def write_required(view):
  @wraps(view)
  @login_required
  def wrapped(*args,**kwargs):
   if not (has_permission(g.web_user,"dine.edit") or has_permission(g.web_user,"delivery.edit")):abort(403)
   return view(*args,**kwargs)
  return wrapped
 def order(row_id,lock=False):
    q=select(OnlineDineOrder).where(OnlineDineOrder.id==row_id,OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.branch_id.in_(branch_ids(g.web_user)));row=db().scalar(q.with_for_update() if lock else q)
    if not row:abort(404)
    return row
 def json_error(exc):db().rollback();return jsonify(error=str(getattr(exc,"orig",exc))),422
 def staff_member(user_id,role,branch):
  user=db().scalar(select(CloudUser).where(CloudUser.id==int(user_id or 0),CloudUser.company_id==g.web_user.company_id,CloudUser.role==role,CloudUser.is_active.is_(True),or_(CloudUser.all_branches.is_(True),CloudUser.id.in_(select(CloudUserBranch.user_id).where(CloudUserBranch.branch_id==branch)))))
  if not user:raise ValueError(role.title()+" is not active for the selected branch")
  return user
 def staff_rows(role,branches):
  return db().scalars(select(CloudUser).where(CloudUser.company_id==g.web_user.company_id,CloudUser.role==role,CloudUser.is_active.is_(True),or_(CloudUser.all_branches.is_(True),CloudUser.id.in_(select(CloudUserBranch.user_id).where(CloudUserBranch.branch_id.in_(branches))))).order_by(CloudUser.display_name)).all()
 def refund_source(source_type,source_gid,lock=False):
  query=None;customer_gid=None
  if source_type=="QUICK_SALE":
   query=select(FinancialProjection).where(FinancialProjection.company_id==g.web_user.company_id,FinancialProjection.entity_type=="SALE",FinancialProjection.global_id==source_gid);source=db().scalar(query.with_for_update() if lock else query);ceiling=Decimal(source.amount) if source else None;branch=source.branch_id if source else None;customer_gid=(source.projection or {}).get("customer_global_id") if source else None
  elif source_type=="DINE_IN":
   query=select(OnlineDineBill).where(OnlineDineBill.company_id==g.web_user.company_id,OnlineDineBill.public_id==source_gid);source=db().scalar(query.with_for_update() if lock else query);ceiling=Decimal(source.total) if source else None;branch=source.branch_id if source else None
   if source:customer_gid=db().scalar(select(OnlineDineOrder.customer_global_id).where(OnlineDineOrder.id==source.order_id,OnlineDineOrder.company_id==g.web_user.company_id))
  else:raise ValueError("Unsupported refund source")
  if not source or branch not in branch_ids(g.web_user):raise ValueError("Refund source is not available")
  return source,ceiling,branch,customer_gid
 def original_allocations(source_type,source_gid,source,ceiling):
  rows=db().scalars(select(CloudPaymentAllocation).where(CloudPaymentAllocation.company_id==g.web_user.company_id,CloudPaymentAllocation.source_type==source_type,CloudPaymentAllocation.source_global_id==source_gid).order_by(CloudPaymentAllocation.allocation_number)).all()
  if rows:return [{"method":x.method_code,"name":x.method_name,"amount":str(x.amount),"reference":x.reference} for x in rows]
  p=(source.projection or {}) if source_type=="QUICK_SALE" else {};method=p.get("payment_method") or (db().scalar(select(OnlineDinePayment.method).where(OnlineDinePayment.bill_id==source.id).order_by(OnlineDinePayment.id)) if source_type=="DINE_IN" else None) or "UNKNOWN";return [{"method":method,"name":method,"amount":str(ceiling),"reference":p.get("payment_reference") or ""}]
 def refunded_total(source_type,source_gid):
  filters=(OnlineFinancialRefund.company_id==g.web_user.company_id,OnlineFinancialRefund.source_type==source_type,OnlineFinancialRefund.source_global_id==source_gid)
  if source_type!="QUICK_SALE":return Decimal(str(db().scalar(select(func.coalesce(func.sum(OnlineFinancialRefund.amount),0)).where(*filters))))
  standalone=Decimal(str(db().scalar(select(func.coalesce(func.sum(OnlineFinancialRefund.amount),0)).where(*filters,OnlineFinancialRefund.reversal_key.is_(None)))));returns=Decimal(str(db().scalar(select(func.coalesce(func.sum(ReturnDocument.total_amount),0)).where(ReturnDocument.company_id==g.web_user.company_id,ReturnDocument.return_type=="SALE_RETURN",ReturnDocument.original_global_id==source_gid))));return standalone+returns
 @app.post("/api/restaurant/floors")
 @write_required
 def create_floor():
  try:
   p=request.get_json() or {};branch=int(p.get("branch_id"));
   if branch not in branch_ids(g.web_user):abort(403)
   if not db().scalar(select(Branch.id).where(Branch.id==branch,Branch.company_id==g.web_user.company_id,Branch.is_active.is_(True))):raise ValueError("Branch is archived")
   public=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineRestaurantFloor).where(OnlineRestaurantFloor.company_id==g.web_user.company_id,OnlineRestaurantFloor.public_id==public))
   if prior:return jsonify(id=prior.id,already_completed=True)
   name=str(p.get("name") or "").strip()[:100]
   if not name:raise ValueError("Floor name is required")
   row=OnlineRestaurantFloor(company_id=g.web_user.company_id,branch_id=branch,public_id=public,name=name,sort_order=int(p.get("sort_order",0)),is_active=True);db().add(row);db().commit();return jsonify(id=row.id,already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/tables")
 @write_required
 def create_table():
  try:
   p=request.get_json() or {};public=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineRestaurantTable).where(OnlineRestaurantTable.company_id==g.web_user.company_id,OnlineRestaurantTable.public_id==public))
   if prior:return jsonify(id=prior.id,already_completed=True)
   floor=db().scalar(select(OnlineRestaurantFloor).where(OnlineRestaurantFloor.id==int(p.get("floor_id")),OnlineRestaurantFloor.company_id==g.web_user.company_id,OnlineRestaurantFloor.is_active.is_(True)))
   if not floor or floor.branch_id not in branch_ids(g.web_user):raise ValueError("Floor is not available")
   if not db().scalar(select(Branch.id).where(Branch.id==floor.branch_id,Branch.company_id==g.web_user.company_id,Branch.is_active.is_(True))):raise ValueError("Branch is archived")
   code=str(p.get("code") or "").strip()[:30];name=str(p.get("name") or "").strip()[:100];seats=int(p.get("seats",4))
   if not code or not name or seats<1:raise ValueError("Valid table code, name and seats are required")
   row=OnlineRestaurantTable(company_id=g.web_user.company_id,branch_id=floor.branch_id,floor_id=floor.id,public_id=public,code=code,name=name,seats=seats,is_active=True);db().add(row);db().commit();return jsonify(id=row.id,already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.get("/dine-in")
 @login_required
 def dine_in_page():
    allowed=branch_ids(g.web_user);active_branch_ids=list(db().scalars(select(Branch.id).where(Branch.company_id==g.web_user.company_id,Branch.id.in_(allowed),Branch.is_active.is_(True))));floors=db().scalars(select(OnlineRestaurantFloor).where(OnlineRestaurantFloor.company_id==g.web_user.company_id,OnlineRestaurantFloor.branch_id.in_(active_branch_ids),OnlineRestaurantFloor.is_active.is_(True)).order_by(OnlineRestaurantFloor.sort_order)).all();tables=db().scalars(select(OnlineRestaurantTable).where(OnlineRestaurantTable.company_id==g.web_user.company_id,OnlineRestaurantTable.branch_id.in_(active_branch_ids),OnlineRestaurantTable.is_active.is_(True)).order_by(OnlineRestaurantTable.name)).all();active=db().scalars(select(OnlineDineOrder).where(OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.order_type=="DINE_IN",OnlineDineOrder.branch_id.in_(active_branch_ids),OnlineDineOrder.status!="CLOSED").order_by(OnlineDineOrder.id.desc())).all();history=db().scalars(select(OnlineDineOrder).where(OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.order_type=="DINE_IN",OnlineDineOrder.branch_id.in_(allowed),OnlineDineOrder.status=="CLOSED").order_by(OnlineDineOrder.closed_at_utc.desc()).limit(100)).all();branches=db().scalars(select(Branch).where(Branch.company_id==g.web_user.company_id,Branch.id.in_(active_branch_ids)).order_by(Branch.name)).all();waiters=staff_rows("WAITER",active_branch_ids);grants={x.id:set(branch_ids(x)) for x in waiters};return render_template("dine_in_acceptance.html",floors=floors,tables=tables,active_orders=active,order_history=history,branches=branches,waiters=waiters,waiter_grants=grants,command_id=str(uuid.uuid4()))
 @app.get("/dine-in/orders/<int:row_id>")
 @login_required
 def dine_order_page(row_id):
    row=order(row_id)
    if g.web_user.role=="RIDER" and (row.order_type!="DELIVERY" or row.rider_user_id!=g.web_user.id):abort(403)
    row.scheduled_for_local=row.scheduled_for_utc
    if row.scheduled_for_local:
     if row.scheduled_for_local.tzinfo is None:row.scheduled_for_local=row.scheduled_for_local.replace(tzinfo=ZoneInfo("UTC"))
     row.scheduled_for_local=row.scheduled_for_local.astimezone(ZoneInfo("Asia/Karachi"))
    lines=db().scalars(select(OnlineDineOrderLine).where(OnlineDineOrderLine.order_id==row.id).order_by(OnlineDineOrderLine.id)).all();placements=db().scalars(select(OnlineDinePlacement).where(OnlineDinePlacement.order_id==row.id).order_by(OnlineDinePlacement.placement_number)).all();products=db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.is_active.is_(True),or_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(True),and_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(None),cast(MasterProjection.attributes["selling_price"].as_string(),Numeric(18,2))>0))).order_by(MasterProjection.name)).all();profiles={p.product_global_id:p for p in db().scalars(select(RestaurantProductProfileProjection).where(RestaurantProductProfileProjection.company_id==g.web_user.company_id,RestaurantProductProfileProjection.branch_id==row.branch_id,RestaurantProductProfileProjection.is_active.is_(True))).all()};kitchen_eligible={p.global_id:_restaurant_product_configuration(p,profiles.get(p.global_id))[1] for p in products};line_kitchen_eligible={line.id:(bool(line.is_kitchen_item) or line.inventory_mode=="MADE_TO_ORDER") for line in lines};settings=db().scalar(select(CompanySettings).where(CompanySettings.company_id==g.web_user.company_id));pos_settings=(settings.pos if settings else {}) or {};methods=[m for m in configured_methods(pos_settings) if m["enabled"] and m["code"]!="CUSTOMER_CREDIT" and (row.order_type!="DELIVERY" or m["category"]!="CASH")];total=sum((Decimal(x.unit_price)*(Decimal(x.placed_quantity)-Decimal(x.cancelled_quantity)) for x in lines),Decimal(0));waiters=staff_rows("WAITER",[row.branch_id]);riders=staff_rows("RIDER",[row.branch_id]);return render_template("dine_order_acceptance.html",order=row,lines=lines,placements=placements,products=products,kitchen_eligible=kitchen_eligible,line_kitchen_eligible=line_kitchen_eligible,settlement_total=float(total),payment_methods=methods,waiters=waiters,riders=riders,discount_presets=configured_discount_presets(pos_settings))
 @app.post("/api/restaurant/orders")
 @write_required
 def open_dine_order():
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineDineOrder).where(OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.public_id==cmd))
   if prior:return jsonify(id=prior.id,version=prior.version,already_completed=True)
   table=db().scalar(select(OnlineRestaurantTable).where(OnlineRestaurantTable.id==int(p.get("table_id")),OnlineRestaurantTable.company_id==g.web_user.company_id,OnlineRestaurantTable.is_active.is_(True)).with_for_update())
   if not table or table.branch_id not in branch_ids(g.web_user):raise ValueError("Table is not available")
   if not db().scalar(select(Branch.id).where(Branch.id==table.branch_id,Branch.company_id==g.web_user.company_id,Branch.is_active.is_(True))):raise ValueError("Branch is archived")
   occupied=db().scalar(select(OnlineDineOrder).where(OnlineDineOrder.table_id==table.id,OnlineDineOrder.status!="CLOSED"))
   if occupied:raise ValueError("Table already has an active order")
   guests=int(p.get("guest_count",1));
   if guests<1:raise ValueError("Guest count must be positive")
   waiter=staff_member(p.get("waiter_user_id"),"WAITER",table.branch_id) if p.get("waiter_user_id") else None
   number=next_document_number(db(),g.web_user.company_id,table.branch_id,"DINE_ORDER","DIN-");row=OnlineDineOrder(company_id=g.web_user.company_id,branch_id=table.branch_id,public_id=cmd,order_number=number,order_type="DINE_IN",table_id=table.id,customer_global_id=p.get("customer_global_id") or None,waiter_user_id=waiter.id if waiter else None,waiter_name=waiter.display_name if waiter else "",opened_by_user_id=g.web_user.id,guest_count=guests,notes=str(p.get("notes") or "")[:1000],status="OPEN",version=1,opened_at_utc=now_utc());db().add(row);db().commit();return jsonify(id=row.id,order_number=row.order_number,version=row.version,already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/orders/<int:row_id>/waiter")
 @login_required
 def assign_dine_waiter(row_id):
  if g.web_user.role not in {"OWNER","ADMIN","MANAGER"}:abort(403)
  try:
   row=order(row_id,True)
   if row.order_type!="DINE_IN" or row.status=="CLOSED":raise ValueError("Only open Dine-In orders can be reassigned")
   p=request.get_json() or {};waiter=staff_member(p.get("waiter_user_id"),"WAITER",row.branch_id)
   row.waiter_user_id=waiter.id;row.waiter_name=waiter.display_name;row.version+=1;db().commit()
   return jsonify(waiter_user_id=waiter.id,waiter_name=waiter.display_name,version=row.version)
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.get("/api/restaurant/order-context")
 @login_required
 def restaurant_order_context():
  branch_id=request.args.get("branch_id",type=int)
  if branch_id not in branch_ids(g.web_user):abort(403)
  riders=staff_rows("RIDER",[branch_id]);zones=db().scalars(select(OnlineDeliveryZone).where(OnlineDeliveryZone.company_id==g.web_user.company_id,OnlineDeliveryZone.branch_id==branch_id,OnlineDeliveryZone.is_active.is_(True)).order_by(OnlineDeliveryZone.name)).all()
  return jsonify(riders=[{"id":x.id,"name":x.display_name,"mobile":x.mobile_number or ""} for x in riders],zones=[{"id":x.id,"name":x.name,"fee":str(x.fee)} for x in zones])
 @app.post("/api/restaurant/service-orders")
 @write_required
 def open_service_order():
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineDineOrder).where(OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.public_id==cmd))
   if prior:return jsonify(id=prior.id,order_number=prior.order_number,version=prior.version,already_completed=True)
   order_type=str(p.get("order_type") or "").upper()
   if order_type not in {"TAKEAWAY","PICKUP"}:raise ValueError("Takeaway or Pickup order type required")
   branch_id=int(p.get("branch_id") or 0)
   if branch_id not in branch_ids(g.web_user) or not db().scalar(select(Branch.id).where(Branch.id==branch_id,Branch.company_id==g.web_user.company_id,Branch.is_active.is_(True))):raise ValueError("Branch is not available")
   customer_gid=str(p.get("customer_global_id") or "").strip() or None;customer=None
   if customer_gid:
    customer=db().scalar(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER",MasterProjection.global_id==customer_gid,MasterProjection.is_active.is_(True)))
    if not customer:raise ValueError("Customer is not available")
   if order_type=="PICKUP" and not customer:raise ValueError("Pickup requires a customer")
   scheduled=None
   if order_type=="PICKUP" and p.get("scheduled_for"):
    try:
     local=datetime.fromisoformat(str(p["scheduled_for"]));local=local.replace(tzinfo=ZoneInfo("Asia/Karachi")) if local.tzinfo is None else local;scheduled=local.astimezone(ZoneInfo("UTC"))
    except ValueError:raise ValueError("Valid pickup time required")
   attrs=(customer.attributes or {}) if customer else {};kind="TAKEAWAY_ORDER" if order_type=="TAKEAWAY" else "PICKUP_ORDER";prefix="TAK-" if order_type=="TAKEAWAY" else "PICK-";number=next_document_number(db(),g.web_user.company_id,branch_id,kind,prefix)
   row=OnlineDineOrder(company_id=g.web_user.company_id,branch_id=branch_id,public_id=cmd,order_number=number,order_type=order_type,table_id=None,customer_global_id=customer_gid,customer_name=customer.name if customer else "Walk-in Customer",customer_mobile=(attrs.get("mobile") or attrs.get("phone") or attrs.get("contact") or "") if customer else "",opened_by_user_id=g.web_user.id,guest_count=1,notes=str(p.get("notes") or "")[:1000],scheduled_for_utc=scheduled,fulfillment_status="PENDING",payment_status="UNPAID",status="OPEN",version=1,opened_at_utc=now_utc());db().add(row);db().commit();return jsonify(id=row.id,order_number=row.order_number,version=row.version,already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.get("/delivery")
 @login_required
 def delivery_page():
  allowed=branch_ids(g.web_user);active_branches=db().scalars(select(Branch).where(Branch.company_id==g.web_user.company_id,Branch.id.in_(allowed),Branch.is_active.is_(True)).order_by(Branch.name)).all();branch_values=[x.id for x in active_branches]
  filters=[OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.branch_id.in_(branch_values or [-1]),OnlineDineOrder.order_type=="DELIVERY"]
  if g.web_user.role=="RIDER":filters.append(OnlineDineOrder.rider_user_id==g.web_user.id)
  orders=db().scalars(select(OnlineDineOrder).where(*filters).order_by(OnlineDineOrder.id.desc()).limit(200)).all();riders=staff_rows("RIDER",branch_values);zones=db().scalars(select(OnlineDeliveryZone).where(OnlineDeliveryZone.company_id==g.web_user.company_id,OnlineDeliveryZone.branch_id.in_(branch_values or [-1]),OnlineDeliveryZone.is_active.is_(True)).order_by(OnlineDeliveryZone.name)).all()
  cash_rows=db().execute(select(OnlineRiderCashEvent.rider_user_id,func.sum(OnlineRiderCashEvent.amount)).where(OnlineRiderCashEvent.company_id==g.web_user.company_id,OnlineRiderCashEvent.branch_id.in_(branch_values or [-1])).group_by(OnlineRiderCashEvent.rider_user_id)).all();rider_balances={rider_id:Decimal(str(amount or 0)) for rider_id,amount in cash_rows}
  return render_template("delivery_orders.html",orders=orders,branches=active_branches,riders=riders,zones=zones,rider_balances=rider_balances,rider_grants={x.id:set(branch_ids(x)) for x in riders})
 @app.post("/api/restaurant/delivery/zones")
 @login_required
 def create_delivery_zone():
  try:
   p=request.get_json() or {};branch_id=int(p.get("branch_id") or 0)
   if branch_id not in branch_ids(g.web_user):abort(403)
   name=str(p.get("name") or "").strip()[:160];fee=_number(p.get("fee",0),"delivery fee",MONEY,False)
   if not name:raise ValueError("Zone name is required")
   row=OnlineDeliveryZone(company_id=g.web_user.company_id,branch_id=branch_id,name=name,fee=fee,is_active=True,created_at_utc=now_utc());db().add(row);db().commit();return jsonify(id=row.id,name=row.name,fee=str(row.fee)),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/delivery/orders")
 @login_required
 def open_delivery_order():
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineDineOrder).where(OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.public_id==cmd))
   if prior:return jsonify(id=prior.id,order_number=prior.order_number,version=prior.version,already_completed=True)
   branch_id=int(p.get("branch_id") or 0)
   if branch_id not in branch_ids(g.web_user) or not db().scalar(select(Branch.id).where(Branch.id==branch_id,Branch.company_id==g.web_user.company_id,Branch.is_active.is_(True))):raise ValueError("Branch is not available")
   name=str(p.get("customer_name") or "").strip()[:160];mobile=str(p.get("customer_mobile") or "").strip()[:40];address=str(p.get("delivery_address") or "").strip()[:500]
   if not name or not mobile or not address:raise ValueError("Customer name, mobile number and delivery address are required")
   rider=staff_member(p.get("rider_user_id"),"RIDER",branch_id);zone=None
   if p.get("delivery_zone_id"):
    zone=db().scalar(select(OnlineDeliveryZone).where(OnlineDeliveryZone.id==int(p["delivery_zone_id"]),OnlineDeliveryZone.company_id==g.web_user.company_id,OnlineDeliveryZone.branch_id==branch_id,OnlineDeliveryZone.is_active.is_(True)))
    if not zone:raise ValueError("Delivery zone is unavailable")
   number=next_document_number(db(),g.web_user.company_id,branch_id,"DELIVERY_ORDER","DEL-")
   row=OnlineDineOrder(company_id=g.web_user.company_id,branch_id=branch_id,public_id=cmd,order_number=number,order_type="DELIVERY",table_id=None,customer_global_id=p.get("customer_global_id") or None,customer_name=name,customer_mobile=mobile,delivery_address=address,rider_user_id=rider.id,rider_name=rider.display_name,rider_mobile=rider.mobile_number or "",delivery_zone_id=zone.id if zone else None,delivery_zone_name=zone.name if zone else "",delivery_charge=zone.fee if zone else 0,fulfillment_status="PENDING",payment_status="UNPAID",opened_by_user_id=g.web_user.id,guest_count=1,notes=str(p.get("notes") or "")[:1000],status="OPEN",version=1,opened_at_utc=now_utc());db().add(row);db().commit();return jsonify(id=row.id,order_number=row.order_number,version=row.version,already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/delivery/orders/<int:row_id>/rider")
 @login_required
 def assign_delivery_rider(row_id):
  try:
   row=order(row_id,True)
   if row.order_type!="DELIVERY" or row.status=="CLOSED":raise ValueError("Only open Delivery orders can be reassigned")
   rider=staff_member((request.get_json() or {}).get("rider_user_id"),"RIDER",row.branch_id)
   row.rider_user_id=rider.id;row.rider_name=rider.display_name;row.rider_mobile=rider.mobile_number or "";row.version+=1;db().commit()
   return jsonify(rider_user_id=rider.id,rider_name=rider.display_name,rider_mobile=row.rider_mobile,version=row.version)
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/delivery/orders/<int:row_id>/status")
 @login_required
 def transition_delivery(row_id):
  transitions={"PENDING":{"PREPARING","CANCELLED"},"PREPARING":{"READY","CANCELLED"},"READY":{"OUT_FOR_DELIVERY","CANCELLED"},"OUT_FOR_DELIVERY":{"DELIVERED"}}
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineRestaurantCommand).where(OnlineRestaurantCommand.company_id==g.web_user.company_id,OnlineRestaurantCommand.command_id==cmd))
   if prior:return jsonify(status=prior.result,already_completed=True)
   row=order(row_id,True)
   if row.order_type!="DELIVERY":raise ValueError("Delivery order required")
   if g.web_user.role=="RIDER" and row.rider_user_id!=g.web_user.id:abort(403)
   target=str(p.get("status") or "").upper();current=row.fulfillment_status or "PENDING"
   if target not in transitions.get(current,set()):raise ValueError(f"Cannot move delivery from {current} to {target}")
   if target=="READY":
    unfinished=db().scalar(select(func.count()).select_from(OnlineKitchenTicket).where(OnlineKitchenTicket.order_id==row.id,OnlineKitchenTicket.status.notin_(["COMPLETED","HANDLED_OFFLINE"])))
    if unfinished:raise ValueError("Kitchen work must be completed before marking Ready")
   if target=="OUT_FOR_DELIVERY" and not db().scalar(select(OnlineDineBill.id).where(OnlineDineBill.order_id==row.id)):raise ValueError("Create the paid or COD bill before dispatch")
   if target=="CANCELLED":
    active=sum((Decimal(x.placed_quantity)-Decimal(x.cancelled_quantity) for x in db().scalars(select(OnlineDineOrderLine).where(OnlineDineOrderLine.order_id==row.id))),Decimal(0))
    if active:raise ValueError("Cancel placed quantities through the audited item cancellation workflow first")
    row.status="CLOSED";row.closed_at_utc=now_utc()
   elif target=="DELIVERED":row.status="CLOSED";row.closed_at_utc=now_utc()
   row.fulfillment_status=target;row.version+=1;db().add(OnlineRestaurantCommand(company_id=g.web_user.company_id,command_id=cmd,command_type="DELIVERY_STATUS",aggregate_public_id=row.public_id,result=target,created_at_utc=now_utc()));db().commit();return jsonify(status=target,already_completed=False)
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/delivery/orders/<int:row_id>/collect-cod")
 @login_required
 def collect_delivery_cod(row_id):
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineRiderCashEvent).where(OnlineRiderCashEvent.company_id==g.web_user.company_id,OnlineRiderCashEvent.command_id==cmd))
   if prior:return jsonify(event_id=prior.id,already_completed=True)
   row=order(row_id,True)
   if row.order_type!="DELIVERY" or row.fulfillment_status not in {"OUT_FOR_DELIVERY","DELIVERED"}:raise ValueError("COD can be collected only after dispatch")
   if g.web_user.role=="RIDER" and row.rider_user_id!=g.web_user.id:abort(403)
   bill=db().scalar(select(OnlineDineBill).where(OnlineDineBill.order_id==row.id).with_for_update())
   if not bill or bill.status not in {"OUTSTANDING","PARTIAL"}:raise ValueError("This order has no outstanding COD bill")
   amount=_number(p.get("amount"),"collection amount",MONEY);remaining=Decimal(bill.total)-Decimal(bill.paid_amount)
   if amount>remaining:raise ValueError("Collection exceeds the outstanding delivery amount")
   event=OnlineRiderCashEvent(company_id=g.web_user.company_id,branch_id=row.branch_id,rider_user_id=row.rider_user_id,order_id=row.id,session_id=None,public_id=str(uuid.uuid4()),command_id=cmd,event_type="COLLECTION",amount=amount,reference=str(p.get("reference") or "")[:120],notes=str(p.get("notes") or "")[:500],recorded_by_user_id=g.web_user.id,created_at_utc=now_utc());db().add(event);db().flush()
   number=int(db().scalar(select(func.coalesce(func.max(CloudPaymentAllocation.allocation_number),0)).where(CloudPaymentAllocation.company_id==g.web_user.company_id,CloudPaymentAllocation.source_global_id==bill.public_id)) or 0)+1
   db().add(OnlineDinePayment(company_id=g.web_user.company_id,branch_id=row.branch_id,bill_id=bill.id,public_id=str(uuid.uuid4()),command_id=cmd+":PAY",method="COD_CASH",amount=amount,reference=event.reference,created_at_utc=now_utc()));db().add(CloudPaymentAllocation(company_id=g.web_user.company_id,branch_id=row.branch_id,source_type="DELIVERY",source_global_id=bill.public_id,allocation_number=number,method_code="COD_CASH",method_name="Cash collected by Rider",category="RIDER_CASH",amount=amount,reference=event.reference,created_at_utc=now_utc()))
   bill.paid_amount=Decimal(bill.paid_amount)+amount;bill.status="SETTLED" if bill.paid_amount==bill.total else "PARTIAL";row.payment_status="PAID" if bill.status=="SETTLED" else "PARTIAL";db().commit();return jsonify(event_id=event.id,remaining=str(Decimal(bill.total)-Decimal(bill.paid_amount)),already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/delivery/riders/<int:rider_id>/handover")
 @login_required
 def handover_rider_cash(rider_id):
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineRiderCashEvent).where(OnlineRiderCashEvent.company_id==g.web_user.company_id,OnlineRiderCashEvent.command_id==cmd))
   if prior:return jsonify(event_id=prior.id,already_completed=True)
   rider=staff_member(rider_id,"RIDER",int(p.get("branch_id") or 0));amount=_number(p.get("amount"),"handover amount",MONEY)
   # Lock the rider row before calculating custody. PostgreSQL rejects FOR UPDATE
   # on aggregate queries, while the rider lock serializes handovers safely.
   db().scalar(select(CloudUser.id).where(CloudUser.id==rider.id).with_for_update())
   balance=Decimal(str(db().scalar(select(func.coalesce(func.sum(OnlineRiderCashEvent.amount),0)).where(OnlineRiderCashEvent.company_id==g.web_user.company_id,OnlineRiderCashEvent.rider_user_id==rider.id)) or 0))
   if amount>balance:raise ValueError("Handover exceeds rider cash custody")
   session=db().scalar(select(CloudPosSession).where(CloudPosSession.company_id==g.web_user.company_id,CloudPosSession.branch_id==int(p.get("branch_id") or 0),CloudPosSession.open_user_id==g.web_user.id,CloudPosSession.status=="OPEN").with_for_update())
   if not session:raise ValueError("Open your POS session before receiving rider cash")
   event=OnlineRiderCashEvent(company_id=g.web_user.company_id,branch_id=session.branch_id,rider_user_id=rider.id,order_id=None,session_id=session.id,public_id=str(uuid.uuid4()),command_id=cmd,event_type="HANDOVER",amount=-amount,reference=str(p.get("reference") or "")[:120],notes=str(p.get("notes") or "")[:500],recorded_by_user_id=g.web_user.id,created_at_utc=now_utc());db().add(event);db().flush();session.expected_cash=Decimal(session.expected_cash)+amount;db().add(CloudDrawerMovement(company_id=g.web_user.company_id,branch_id=session.branch_id,session_id=session.id,public_id=str(uuid.uuid4()),source_key="RIDER_HANDOVER:"+event.public_id,movement_kind="RIDER_CASH_HANDOVER",direction="IN",amount=amount,reason="Cash handed over by "+rider.display_name,source_global_id=event.public_id,recorded_by_user_id=g.web_user.id,occurred_at_utc=now_utc()));db().commit();return jsonify(event_id=event.id,balance=str(balance-amount),already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/orders/<int:row_id>/settle")
 @write_required
 def settle_dine_order(row_id):
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineDineSettlement).where(OnlineDineSettlement.company_id==g.web_user.company_id,OnlineDineSettlement.command_id==cmd))
   if prior:return jsonify(settlement_id=prior.id,already_completed=True)
   row=order(row_id,True)
   if row.order_type=="DELIVERY" and not has_permission(g.web_user,"delivery.settle"):abort(403)
   existing=db().scalar(select(OnlineDineSettlement).where(OnlineDineSettlement.order_id==row.id))
   if existing:return jsonify(settlement_id=existing.id,already_completed=True)
   lines=db().scalars(select(OnlineDineOrderLine).where(OnlineDineOrderLine.order_id==row.id).with_for_update()).all()
   if not lines or any(Decimal(x.quantity)>Decimal(x.placed_quantity)+Decimal(x.cancelled_quantity) for x in lines):raise ValueError("Place or remove all draft quantities before settlement")
   unfinished=db().scalar(select(func.count()).select_from(OnlineKitchenTicket).where(OnlineKitchenTicket.order_id==row.id,OnlineKitchenTicket.status.notin_(["COMPLETED","HANDLED_OFFLINE"])))
   if unfinished:raise ValueError("Kitchen work must be completed before settlement")
   subtotal=sum((Decimal(x.unit_price)*(Decimal(x.placed_quantity)-Decimal(x.cancelled_quantity)) for x in lines),Decimal(0)).quantize(MONEY);line_discount=sum(((Decimal(x.discount_amount or 0)*(Decimal(x.placed_quantity)-Decimal(x.cancelled_quantity))/Decimal(x.quantity)).quantize(MONEY) if Decimal(x.quantity) else Decimal(0) for x in lines),Decimal(0)).quantize(MONEY);delivery_charge=Decimal(row.delivery_charge or 0) if row.order_type=="DELIVERY" else Decimal(0)
   # The legacy `discount` amount remains accepted for older clients.
   discount_kind=p.get("discount_type") or ("FIXED" if p.get("discount") not in (None,"",0,"0") else "NONE");discount_input=p.get("discount_value",p.get("discount",0))
   try:has_order_discount=str(discount_kind).upper()!="NONE" and Decimal(str(discount_input or 0))!=0
   except (InvalidOperation,TypeError,ValueError):has_order_discount=False
   if has_order_discount and not has_permission(g.web_user,"pos.discount"):abort(403)
   try:complimentary=str(discount_kind).upper()=="PERCENT" and Decimal(str(discount_input or 0))==100
   except (InvalidOperation,TypeError,ValueError):complimentary=False
   if complimentary and not has_permission(g.web_user,"pos.comp"):abort(403)
   discount_kind,discount_value,order_discount,total_before_tax=calculate_discount(subtotal-line_discount,discount_kind,discount_input);discount=(line_discount+order_discount).quantize(MONEY)
   settings=db().scalar(select(CompanySettings).where(CompanySettings.company_id==g.web_user.company_id))
   tax,total,tax_config=calculate_tax(settings.pos if settings else {},total_before_tax+delivery_charge,row.order_type,row.branch_id)
   requested_method=str(p.get("payment_method") or "").upper()
   cod=row.order_type=="DELIVERY" and requested_method=="COD"
   if cod:
    allocations=[]
   elif requested_method=="CUSTOMER_CREDIT":
    if row.order_type=="DELIVERY":raise ValueError("Delivery orders must be fully paid before dispatch")
    if p.get("payment_allocations"):raise ValueError("Customer Credit cannot be combined with other payment methods")
    allocations=[{"method":"CUSTOMER_CREDIT","method_name":"Customer Credit","category":"RECEIVABLE","amount":total,"reference":""}]
   else:
    try:allocations=validate_allocations(p,configured_methods(settings.pos if settings else {}),total)
    except ValueError as exc:raise ValueError(str(exc))
    if any(x["method"]=="CUSTOMER_CREDIT" for x in allocations):raise ValueError("Customer Credit cannot be combined with other payment methods")
    if row.order_type=="DELIVERY" and any(x["category"]=="CASH" for x in allocations):raise ValueError("Use Cash on Delivery for rider-collected cash; cashier cash cannot settle a Delivery order")
   method="COD" if cod else (allocations[0]["method"] if len(allocations)==1 else "SPLIT");cash_total=sum((x["amount"] for x in allocations if x["category"]=="CASH"),Decimal(0))
   customer=db().scalar(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER",MasterProjection.global_id==row.customer_global_id,MasterProjection.is_active.is_(True)).with_for_update()) if row.customer_global_id else None
   if method=="CUSTOMER_CREDIT":
    if not row.customer_global_id:raise ValueError("Customer Credit requires a customer")
    if not customer:raise ValueError("Customer is not available")
   bill=OnlineDineBill(company_id=g.web_user.company_id,branch_id=row.branch_id,order_id=row.id,public_id=str(uuid.uuid4()),bill_number=next_document_number(db(),g.web_user.company_id,row.branch_id,"DINE_BILL","BILL-"),subtotal=subtotal,discount=discount,tax=tax,total=total,paid_amount=0 if cod else total,status="OUTSTANDING" if cod else "SETTLED",issued_at_utc=now_utc());db().add(bill);db().flush()
   for n,a in enumerate(allocations,1):db().add(OnlineDinePayment(company_id=g.web_user.company_id,branch_id=row.branch_id,bill_id=bill.id,public_id=str(uuid.uuid4()),command_id=cmd+":PAY:"+str(n),method=a["method"],amount=a["amount"],reference=a["reference"],created_at_utc=now_utc()));db().add(CloudPaymentAllocation(company_id=g.web_user.company_id,branch_id=row.branch_id,source_type="DINE_IN",source_global_id=bill.public_id,allocation_number=n,method_code=a["method"],method_name=a["method_name"],category=a["category"],amount=a["amount"],reference=a["reference"],created_at_utc=now_utc()))
   required=bool(((settings.pos if settings else {}) or {}).get("require_cash_session",False));cash_session=None
   if cash_total:
    cash_session=db().scalar(select(CloudPosSession).where(CloudPosSession.company_id==g.web_user.company_id,CloudPosSession.branch_id==row.branch_id,CloudPosSession.open_user_id==g.web_user.id,CloudPosSession.status=="OPEN").with_for_update())
    if required and not cash_session:raise ValueError("Open your POS session before accepting cash")
    if cash_session:cash_session.expected_cash=Decimal(cash_session.expected_cash)+cash_total;db().add(CloudDrawerMovement(company_id=g.web_user.company_id,branch_id=row.branch_id,session_id=cash_session.id,public_id=str(uuid.uuid4()),source_key="DINE_CASH:"+bill.public_id,movement_kind="DINE_IN_CASH",direction="IN",amount=cash_total,reason="Dine-In "+bill.bill_number,source_global_id=bill.public_id,recorded_by_user_id=g.web_user.id,occurred_at_utc=now_utc()))
   if method=="CUSTOMER_CREDIT":db().add(CustomerLedgerEntry(company_id=g.web_user.company_id,branch_id=row.branch_id,customer_global_id=row.customer_global_id,entry_type="DINE_IN_CREDIT",reference=bill.bill_number,description="Dine-In customer credit",debit=total,credit=0,payment_method="CUSTOMER_CREDIT",notes=row.notes,occurred_at_utc=now_utc(),created_at_utc=now_utc(),created_by_user_id=g.web_user.id))
   settlement=OnlineDineSettlement(company_id=g.web_user.company_id,order_id=row.id,bill_id=bill.id,public_id=str(uuid.uuid4()),command_id=cmd,settled_by_user_id=g.web_user.id,settled_at_utc=now_utc());db().add(settlement);row.payment_status="UNPAID" if cod else "PAID";row.status="OPEN" if cod else "CLOSED";row.closed_at_utc=None if cod else now_utc();row.version+=1;customer_attrs=(customer.attributes or {}) if customer else {};db().add(FinancialProjection(company_id=g.web_user.company_id,branch_id=row.branch_id,entity_type="SALE",global_id=bill.public_id,status="ACTIVE",document_number=bill.bill_number,amount=total,projection={"source":row.order_type,"order_global_id":row.public_id,"order_number":row.order_number,"payment_method":method,"payment_allocations":[{"method":a["method"],"name":a["method_name"],"category":a["category"],"amount":str(a["amount"]),"reference":a["reference"]} for a in allocations],"customer_global_id":row.customer_global_id,"customer_name":row.customer_name or (customer.name if customer else "Walk-in Customer"),"customer_phone":row.customer_mobile or customer_attrs.get("mobile") or customer_attrs.get("phone") or customer_attrs.get("contact", ""),"delivery_address":row.delivery_address,"delivery_zone":row.delivery_zone_name,"delivery_charge":str(delivery_charge),"waiter_name":row.waiter_name,"rider_name":row.rider_name,"rider_mobile":row.rider_mobile,"created_by_cloud_user_id":g.web_user.id,"created_by_cloud_user":g.web_user.display_name,"subtotal":str(subtotal),"discount_type":discount_kind,"discount_value":str(discount_value),"discount_amount":str(discount),"tax_amount":str(tax),"net_total":str(total)},updated_at_utc=now_utc()));db().commit();return jsonify(settlement_id=settlement.id,bill_id=bill.id,total=float(total),payment_status=row.payment_status,already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/refunds")
 @write_required
 def connected_refund():
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineFinancialRefund).where(OnlineFinancialRefund.company_id==g.web_user.company_id,OnlineFinancialRefund.command_id==cmd))
   if prior:return jsonify(refund_id=prior.id,already_completed=True)
   source_type=str(p.get("source_type") or "").upper();source_gid=str(p.get("source_global_id") or "");method=str(p.get("method") or "").upper();amount=_number(p.get("amount"),"refund amount",MONEY);reason=str(p.get("reason") or "").strip()[:1000];reference=str(p.get("reference") or "").strip()[:120]
   settings=db().scalar(select(CompanySettings).where(CompanySettings.company_id==g.web_user.company_id));methods=configured_refund_methods(settings.pos if settings else {});configured=next((x for x in methods if x["code"]==method),None)
   if method=="CUSTOMER_CREDIT":configured={"name":"Customer Credit","reference_required":False}
   if not configured:raise ValueError("Refund method is unavailable")
   if not reason:raise ValueError("Refund reason is required")
   if configured.get("reference_required") and not reference:raise ValueError(configured["name"]+" requires a reference")
   source,ceiling,branch,customer_gid=refund_source(source_type,source_gid,True)
   # The source lock serializes a lost-ACK retry racing the original request.
   prior=db().scalar(select(OnlineFinancialRefund).where(OnlineFinancialRefund.company_id==g.web_user.company_id,OnlineFinancialRefund.command_id==cmd))
   if prior:return jsonify(refund_id=prior.id,already_completed=True)
   refunded=refunded_total(source_type,source_gid)
   if refunded+amount>ceiling:raise ValueError("Refund exceeds original transaction")
   refund_number=next_document_number(db(),g.web_user.company_id,branch,"FINANCIAL_REFUND","REF-");refund=OnlineFinancialRefund(company_id=g.web_user.company_id,branch_id=branch,public_id=str(uuid.uuid4()),command_id=cmd,source_type=source_type,source_global_id=source_gid,method=method,amount=amount,reference=reference,reason=reason,created_by_user_id=g.web_user.id,created_at_utc=now_utc());db().add(refund);db().flush()
   if method=="CASH":
    cash=db().scalar(select(CloudPosSession).where(CloudPosSession.company_id==g.web_user.company_id,CloudPosSession.branch_id==branch,CloudPosSession.open_user_id==g.web_user.id,CloudPosSession.status=="OPEN").with_for_update())
    if not cash:raise ValueError("Cash refund requires your open POS session")
    cash.expected_cash=Decimal(cash.expected_cash)-amount;db().add(CloudDrawerMovement(company_id=g.web_user.company_id,branch_id=branch,session_id=cash.id,public_id=str(uuid.uuid4()),source_key="REFUND:"+refund.public_id,movement_kind="SALE_REFUND",direction="OUT",amount=amount,reason=reason,source_global_id=refund.public_id,recorded_by_user_id=g.web_user.id,occurred_at_utc=now_utc()))
   elif method=="CUSTOMER_CREDIT":
    if not customer_gid:raise ValueError("Customer Credit refund requires a customer")
    db().add(CustomerLedgerEntry(company_id=g.web_user.company_id,branch_id=branch,customer_global_id=customer_gid,entry_type="SALE_REFUND",reference=refund_number,description="Customer Credit refund",debit=0,credit=amount,payment_method="CUSTOMER_CREDIT",notes=reason,occurred_at_utc=now_utc(),created_at_utc=now_utc(),created_by_user_id=g.web_user.id))
   db().add(FinancialProjection(company_id=g.web_user.company_id,branch_id=branch,entity_type="REFUND",global_id=refund.public_id,status="ACTIVE",document_number=refund_number,amount=-amount,projection={"source_type":source_type,"source_global_id":source_gid,"refund_method":method,"refund_reference":reference,"reason":reason},updated_at_utc=now_utc()));db().commit();return jsonify(refund_id=refund.id,receipt_url=url_for("refund_receipt",row_id=refund.id),already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.get("/refunds/new")
 @login_required
 def connected_refund_page():
    settings=db().scalar(select(CompanySettings).where(CompanySettings.company_id==g.web_user.company_id));methods=configured_refund_methods(settings.pos if settings else {})+[{'code':'CUSTOMER_CREDIT','name':'Customer Credit','reference_required':False}];return render_template("connected_refund.html",source_type=str(request.args.get("source_type") or "QUICK_SALE").upper(),source_global_id=str(request.args.get("source_global_id") or ""),refund_methods=methods)
 @app.get("/api/restaurant/refunds/source")
 @login_required
 def connected_refund_source():
  try:
   source_type=str(request.args.get("source_type") or "").upper();source_gid=str(request.args.get("source_global_id") or "");source,ceiling,branch,_=refund_source(source_type,source_gid);refunded=refunded_total(source_type,source_gid);return jsonify(total=str(ceiling),refunded=str(refunded),remaining=str(max(Decimal(0),ceiling-refunded)),allocations=original_allocations(source_type,source_gid,source,ceiling))
  except ValueError as exc:return jsonify(error=str(exc)),404
 @app.get("/kitchen-kds")
 @login_required
 def connected_kds_page():
    view="completed" if str(request.args.get("view") or "").lower()=="completed" else "active";tickets,grouped,orders,signature=kds_snapshot(view);return render_template("connected_kds.html",tickets=tickets,ticket_lines=grouped,ticket_orders=orders,view=view,kds_signature=signature)
 @app.get("/api/restaurant/kds/snapshot")
 @login_required
 def connected_kds_snapshot():
    view="completed" if str(request.args.get("view") or "").lower()=="completed" else "active";tickets,grouped,orders,signature=kds_snapshot(view);return jsonify(html=render_template("connected_kds_board.html",tickets=tickets,ticket_lines=grouped,ticket_orders=orders,view=view),signature=signature,tickets=[{"id":x.id,"status":x.status,"updated_at":x.updated_at_utc.isoformat()} for x in tickets])
 @app.get("/kitchen-kds/tickets/<int:ticket_id>/print")
 @login_required
 def print_kitchen_ticket(ticket_id):
    permission="kds.reprint" if request.args.get("reprint")=="1" else "kds.print"
    if not has_permission(g.web_user,permission):abort(403)
    ticket=db().scalar(select(OnlineKitchenTicket).where(OnlineKitchenTicket.id==ticket_id,OnlineKitchenTicket.company_id==g.web_user.company_id,OnlineKitchenTicket.branch_id.in_(branch_ids(g.web_user))))
    if not ticket:abort(404)
    row=db().scalar(select(OnlineDineOrder).where(OnlineDineOrder.id==ticket.order_id,OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.branch_id==ticket.branch_id))
    if not row:abort(404)
    table=db().get(OnlineRestaurantTable,row.table_id) if row.table_id else None;lines=db().scalars(select(OnlineKitchenTicketLine).where(OnlineKitchenTicketLine.ticket_id==ticket.id).order_by(OnlineKitchenTicketLine.id)).all()
    if not lines:abort(404)
    width=58 if request.args.get("paper")=="58" else 80
    created=ticket.created_at_utc
    if created.tzinfo is None:created=created.replace(tzinfo=ZoneInfo("UTC"))
    created=created.astimezone(ZoneInfo("Asia/Karachi"))
    settings=g.get("company_settings");business=(settings.business or {}) if settings else {};restaurant_name=business.get("restaurant_name") or business.get("name") or "KAANIX RESTAURANT"
    return render_template("kitchen_ticket_print_compact.html",ticket=ticket,order=row,table=table,lines=lines,paper_width=width,created_local=created,reprint=request.args.get("reprint")=="1",auto_print=request.args.get("print")=="1",restaurant_name=restaurant_name)
 @app.post("/api/restaurant/kds/<int:ticket_id>/transition")
 @login_required
 def transition_kds(ticket_id):
  if not has_permission(g.web_user,"kds.update"):abort(403)
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineRestaurantCommand).where(OnlineRestaurantCommand.company_id==g.web_user.company_id,OnlineRestaurantCommand.command_id==cmd))
   if prior:return jsonify(status=prior.result,already_completed=True)
   ticket=db().scalar(select(OnlineKitchenTicket).where(OnlineKitchenTicket.id==ticket_id,OnlineKitchenTicket.company_id==g.web_user.company_id,OnlineKitchenTicket.branch_id.in_(branch_ids(g.web_user))).with_for_update())
   if not ticket:abort(404)
   target=str(p.get("target") or "").upper();allowed={"NEW":"PREPARING","PREPARING":"READY","READY":"COMPLETED"}
   if allowed.get(ticket.status)!=target:raise ValueError("Invalid kitchen state transition")
   ticket.status=target;ticket.updated_at_utc=now_utc();ticket.alert_kitchen=target!="COMPLETED";rows=db().scalars(select(OnlineKitchenTicketLine).where(OnlineKitchenTicketLine.ticket_id==ticket.id).with_for_update()).all()
   for line in rows:
    if not line.status.startswith("CANCELLED_"):line.status=target
   db().add(OnlineRestaurantCommand(company_id=g.web_user.company_id,command_id=cmd,command_type="KDS_TRANSITION",aggregate_public_id=ticket.public_id,result=target));db().commit();return jsonify(status=target,already_completed=False)
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/orders/<int:row_id>/cancel")
 @write_required
 def cancel_dine_line(row_id):
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineDineCancellation).where(OnlineDineCancellation.company_id==g.web_user.company_id,OnlineDineCancellation.command_id==cmd))
   if prior:return jsonify(cancellation_id=prior.id,disposition=prior.disposition,already_completed=True)
   row=order(row_id,True);line=db().scalar(select(OnlineDineOrderLine).where(OnlineDineOrderLine.id==int(p.get("line_id")),OnlineDineOrderLine.order_id==row.id).with_for_update())
   if not line:raise ValueError("Order line not found")
   quantity=_number(p.get("quantity"),"cancellation quantity");available=Decimal(line.placed_quantity)-Decimal(line.cancelled_quantity)
   if quantity>available:raise ValueError("Cancellation exceeds placed quantity")
   states=db().scalars(select(OnlineKitchenTicketLine.status).where(OnlineKitchenTicketLine.order_line_id==line.id)).all();prepared=any(x in {"PREPARING","READY","COMPLETED"} for x in states);state="PREPARED" if prepared else "PENDING";disposition=str(p.get("disposition") or "").upper()
   if line.inventory_mode=="MADE_TO_ORDER" and disposition!="WASTE":raise ValueError("Made-to-order cancellation must be WASTE")
   if line.inventory_mode!="MADE_TO_ORDER" and ((prepared and disposition!="WASTE") or (not prepared and disposition not in {"RETURN_TO_STOCK","WASTE"})):raise ValueError("Invalid cancellation disposition for preparation state")
   reason=str(p.get("reason") or "").strip()[:1000]
   if not reason:raise ValueError("Cancellation reason is required")
   cancel=OnlineDineCancellation(company_id=g.web_user.company_id,order_id=row.id,order_line_id=line.id,public_id=str(uuid.uuid4()),command_id=cmd,quantity=quantity,disposition=disposition,preparation_state=state,reason=reason,created_at_utc=now_utc());db().add(cancel);line.cancelled_quantity=Decimal(line.cancelled_quantity)+quantity;remaining=quantity
   kitchen_rows=db().scalars(select(OnlineKitchenTicketLine).where(OnlineKitchenTicketLine.order_line_id==line.id).order_by(OnlineKitchenTicketLine.id.desc()).with_for_update()).all()
   for kitchen_line in kitchen_rows:
    eligible=Decimal(kitchen_line.quantity)-Decimal(kitchen_line.cancelled_quantity)
    if eligible<=0:continue
    applied=min(remaining,eligible);kitchen_line.cancelled_quantity=Decimal(kitchen_line.cancelled_quantity)+applied
    if kitchen_line.cancelled_quantity==kitchen_line.quantity:kitchen_line.status="CANCELLED_RTS" if disposition=="RETURN_TO_STOCK" else "CANCELLED_WASTE"
    remaining-=applied
    if remaining<=0:break
   row.version+=1
   if disposition=="RETURN_TO_STOCK":db().add(StockMovement(company_id=g.web_user.company_id,branch_id=row.branch_id,event_id=cancel.public_id,product_global_id=line.product_global_id,movement_type="DINE_CANCELLATION_RTS",quantity_delta=quantity,occurred_at_utc=now_utc(),metadata_json={"order":row.public_id,"line":line.public_id,"reason":reason}))
   db().commit();return jsonify(cancellation_id=cancel.id,disposition=disposition,preparation_state=state,already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/orders/<int:row_id>/place")
 @write_required
 def place_dine_order(row_id):
  try:
   p=request.get_json() or {};cmd=_uuid(p.get("command_id"));prior=db().scalar(select(OnlineDinePlacement).where(OnlineDinePlacement.company_id==g.web_user.company_id,OnlineDinePlacement.command_id==cmd))
   if prior:return jsonify(placement_id=prior.id,already_completed=True)
   row=order(row_id,True)
   # Recheck behind the aggregate lock: two simultaneous copies can both miss
   # the optimistic pre-check, but only the first may create placement effects.
   prior=db().scalar(select(OnlineDinePlacement).where(OnlineDinePlacement.company_id==g.web_user.company_id,OnlineDinePlacement.command_id==cmd))
   if prior:return jsonify(placement_id=prior.id,already_completed=True)
   if row.status=="CLOSED":raise ValueError("Order is closed")
   if int(p.get("expected_version",row.version))!=row.version:raise ValueError("Order changed; refresh before placing")
   lines=db().scalars(select(OnlineDineOrderLine).where(OnlineDineOrderLine.order_id==row.id).order_by(OnlineDineOrderLine.id).with_for_update()).all();pending=[(x,(Decimal(x.quantity)-Decimal(x.placed_quantity)-Decimal(x.cancelled_quantity)).quantize(QTY)) for x in lines];pending=[x for x in pending if x[1]>0]
   if not pending:raise ValueError("No new quantities to place")
   number=(db().scalar(select(func.coalesce(func.max(OnlineDinePlacement.placement_number),0)).where(OnlineDinePlacement.order_id==row.id)) or 0)+1;placement=OnlineDinePlacement(company_id=g.web_user.company_id,order_id=row.id,public_id=str(uuid.uuid4()),command_id=cmd,placement_number=number,placed_by_user_id=g.web_user.id,handled_offline=False,placed_at_utc=now_utc());db().add(placement);db().flush();effects={};sources={};kitchen_lines=[]
   for line,delta in pending:
    db().add(OnlineDinePlacementLine(placement_id=placement.id,order_line_id=line.id,quantity=delta));product=_product(db(),g.web_user.company_id,line.product_global_id,True)
    if line.inventory_mode=="MADE_TO_ORDER":
     recipe=db().scalar(select(RestaurantRecipeConfigProjection).where(RestaurantRecipeConfigProjection.company_id==g.web_user.company_id,RestaurantRecipeConfigProjection.branch_id==row.branch_id,RestaurantRecipeConfigProjection.finished_product_global_id==line.product_global_id,RestaurantRecipeConfigProjection.is_active.is_(True)).with_for_update())
     if not recipe:raise ValueError("Active recipe required for "+line.product_name)
     ingredients=db().scalars(select(RestaurantRecipeConfigIngredientProjection).where(RestaurantRecipeConfigIngredientProjection.recipe_projection_id==recipe.id)).all();yield_qty=_number(recipe.yield_quantity,"recipe yield")
     if not ingredients:raise ValueError("Recipe ingredients required for "+line.product_name)
     for ingredient in ingredients:required=(_number(ingredient.quantity,"ingredient quantity")*delta/yield_qty).quantize(QTY);effects[ingredient.product_global_id]=effects.get(ingredient.product_global_id,Decimal(0))+required;sources.setdefault(ingredient.product_global_id,[]).append(line.public_id)
    else:effects[line.product_global_id]=effects.get(line.product_global_id,Decimal(0))+delta;sources.setdefault(line.product_global_id,[]).append(line.public_id)
    if line.is_kitchen_item or line.inventory_mode=="MADE_TO_ORDER":kitchen_lines.append((line,delta))
    line.placed_quantity=Decimal(line.placed_quantity)+delta
   for gid,amount in effects.items():
    _product(db(),g.web_user.company_id,gid,True)
    if _stock(db(),g.web_user.company_id,row.branch_id,gid)<amount:raise ValueError("Insufficient stock for placement")
    mode="DINE_MTO_CONSUMPTION" if gid in sources and any(x.inventory_mode=="MADE_TO_ORDER" and x.public_id in sources[gid] for x,_ in pending) else "DINE_PLACEMENT"
    db().add(StockMovement(company_id=g.web_user.company_id,branch_id=row.branch_id,event_id=placement.public_id,product_global_id=gid,movement_type=mode,quantity_delta=-amount,occurred_at_utc=now_utc(),metadata_json={"order":row.public_id,"placement":placement.public_id,"source_lines":sources[gid]}))
   ticket=None
   if kitchen_lines:
    ticket=OnlineKitchenTicket(company_id=g.web_user.company_id,branch_id=row.branch_id,order_id=row.id,placement_id=placement.id,public_id=str(uuid.uuid4()),ticket_number=next_document_number(db(),g.web_user.company_id,row.branch_id,"KITCHEN_TICKET","KOT-"),status="NEW",handled_offline=False,alert_kitchen=True,created_at_utc=now_utc(),updated_at_utc=now_utc());db().add(ticket);db().flush()
    ticket_lines=[]
    for line,delta in kitchen_lines:
     ticket_line=OnlineKitchenTicketLine(ticket_id=ticket.id,order_line_id=line.id,product_name=line.product_name,quantity=delta,cancelled_quantity=0,status="NEW",notes=line.notes);db().add(ticket_line);ticket_lines.append(ticket_line)
    table=db().get(OnlineRestaurantTable,row.table_id) if row.table_id else None;business=((g.get("company_settings").business or {}).get("restaurant_name") if g.get("company_settings") else None) or "KAANIX RESTAURANT"
    enqueue_kot(db(),ticket,row,table,ticket_lines,business)
   row.status="PLACED";row.version+=1;db().commit();kitchen=len(kitchen_lines);message=(f"KOT {ticket.ticket_number} created for {kitchen} kitchen line{'s' if kitchen!=1 else ''}." if ticket else "Placement recorded. No Kitchen KDS ticket was created because all new quantities are Direct / no KDS items.");return jsonify(placement_id=placement.id,ticket_id=ticket.id if ticket else None,version=row.version,kitchen_line_count=kitchen,direct_line_count=len(pending)-kitchen,message=message,already_completed=False),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
 @app.post("/api/restaurant/orders/<int:row_id>/lines")
 @write_required
 def add_dine_line(row_id):
  try:
   p=request.get_json() or {};row=order(row_id,True)
   if row.status in {"CLOSED","PAID"}:raise ValueError("Order is closed")
   if int(p.get("expected_version",row.version))!=row.version:raise ValueError("Order changed; refresh before editing")
   gid=str(p.get("product_global_id") or "");product=_product(db(),g.web_user.company_id,gid);quantity=_menu_quantity(p.get("quantity"));line_id=_uuid(p.get("line_id"),"line identity");unit_price=_number((product.attributes or {}).get("selling_price",0),"price",MONEY,False);discount_type,discount_value,discount_amount,_=calculate_discount((unit_price*quantity).quantize(MONEY),p.get("discount_type"),p.get("discount_value",0))
   if discount_type!="NONE" and discount_value and not has_permission(g.web_user,"pos.discount"):abort(403)
   if discount_type=="PERCENT" and discount_value==100 and not has_permission(g.web_user,"pos.comp"):abort(403)
   existing=db().scalar(select(OnlineDineOrderLine).where(OnlineDineOrderLine.company_id==g.web_user.company_id,OnlineDineOrderLine.public_id==line_id))
   if existing:
    if existing.order_id!=row.id:raise ValueError("Line belongs to another order")
    if quantity<Decimal(existing.placed_quantity)+Decimal(existing.cancelled_quantity):raise ValueError("Placed quantity requires cancellation")
    existing.quantity=quantity;existing.discount_type=discount_type;existing.discount_value=discount_value;existing.discount_amount=discount_amount;existing.notes=str(p.get("notes") or "")[:500]
   else:
    a=product.attributes or {};profile=_restaurant_product_profile(db(),g.web_user.company_id,row.branch_id,gid);mode,is_kitchen_item=_restaurant_product_configuration(product,profile);existing=OnlineDineOrderLine(company_id=g.web_user.company_id,order_id=row.id,public_id=line_id,product_global_id=gid,product_name=product.name,quantity=quantity,placed_quantity=0,cancelled_quantity=0,unit_price=unit_price,discount_type=discount_type,discount_value=discount_value,discount_amount=discount_amount,inventory_mode=mode,is_kitchen_item=is_kitchen_item,notes=str(p.get("notes") or "")[:500]);db().add(existing)
   row.version+=1;db().commit();return jsonify(line_id=existing.id,version=row.version),201
  except (ValueError,IntegrityError) as exc:return json_error(exc)
