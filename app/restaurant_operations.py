"""Connected Recipe/BOM, kitchen production and warehouse operations.

All inventory mutations are immutable StockMovement rows guarded by a durable
company-scoped command identity.  PostgreSQL row locks serialize competing
operations for each affected product.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
import uuid

from flask import abort, g, jsonify, render_template, request
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import (Branch, JSON_DOCUMENT, MasterProjection, RestaurantRecipeConfigIngredientProjection,
    RestaurantRecipeConfigProjection, RestaurantUomConfigProjection, RestaurantUomConversionProjection,
    RestaurantWarehouseConfigProjection, StockMovement, now_utc)
from .document_numbers import next_document_number

PK = Integer().with_variant(__import__("sqlalchemy").BigInteger(), "postgresql")
QTY = Decimal("0.000001")


class OnlineRecipeVersion(Base):
    __tablename__ = "online_recipe_versions"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    recipe_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    version_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    finished_product_global_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    yield_quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    yield_uom_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    mode: Mapped[str] = mapped_column(String(40), nullable=False)
    calculated_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("cloud_users.id"), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now_utc)
    __table_args__ = (UniqueConstraint("company_id", "version_global_id"),
        UniqueConstraint("company_id", "recipe_global_id", "version_number"),)


class OnlineRecipeVersionIngredient(Base):
    __tablename__ = "online_recipe_version_ingredients"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    recipe_version_id: Mapped[int] = mapped_column(ForeignKey("online_recipe_versions.id"), nullable=False, index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    product_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    uom_global_id: Mapped[str] = mapped_column(String(36), nullable=False)
    stock_quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    __table_args__ = (UniqueConstraint("recipe_version_id", "sequence"),)


class OnlineInventoryOperation(Base):
    __tablename__ = "online_inventory_operations"
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    public_id: Mapped[str] = mapped_column(String(36), nullable=False)
    command_id: Mapped[str] = mapped_column(String(100), nullable=False)
    operation_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    reference: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    source_warehouse_global_id: Mapped[str | None] = mapped_column(String(36))
    destination_warehouse_global_id: Mapped[str | None] = mapped_column(String(36))
    recipe_version_global_id: Mapped[str | None] = mapped_column(String(36))
    payload: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("cloud_users.id"), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now_utc)
    __table_args__ = (UniqueConstraint("company_id", "public_id"), UniqueConstraint("company_id", "command_id"),)


def _qty(value, label="quantity", positive=True):
    try: result = Decimal(str(value)).quantize(QTY, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError): raise ValueError("Invalid " + label)
    if not result.is_finite() or (positive and result <= 0): raise ValueError("Invalid " + label)
    return result


def _uuid(value, label="command identity"):
    try: return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError): raise ValueError("Valid " + label + " required")


def _product(session, company_id, gid, lock=False):
    query = select(MasterProjection).where(MasterProjection.company_id == company_id,
        MasterProjection.entity_type == "PRODUCT", MasterProjection.global_id == gid,
        MasterProjection.is_active.is_(True))
    row = session.scalar(query.with_for_update() if lock else query)
    if not row: raise ValueError("Product is not available")
    return row


def _warehouse(session, company_id, branch_ids, gid, lock=False):
    query = select(RestaurantWarehouseConfigProjection).where(
        RestaurantWarehouseConfigProjection.company_id == company_id,
        RestaurantWarehouseConfigProjection.branch_id.in_(branch_ids),
        RestaurantWarehouseConfigProjection.warehouse_global_id == gid,
        RestaurantWarehouseConfigProjection.is_active.is_(True))
    row = session.scalar(query.with_for_update() if lock else query)
    if not row: raise ValueError("Warehouse is not available")
    return row


def warehouse_stock(session, company_id, branch_id, warehouse, product_gid):
    scope = StockMovement.warehouse_global_id == warehouse.warehouse_global_id
    if warehouse.is_default:
        scope = or_(scope, StockMovement.warehouse_global_id.is_(None))
    return Decimal(str(session.scalar(select(func.coalesce(func.sum(StockMovement.quantity_delta), 0)).where(
        StockMovement.company_id == company_id, StockMovement.branch_id == branch_id,
        StockMovement.product_global_id == product_gid, scope))))


def _movement(operation, warehouse_gid, product_gid, movement_type, delta, metadata):
    return StockMovement(company_id=operation.company_id, branch_id=operation.branch_id,
        warehouse_global_id=warehouse_gid, event_id=operation.public_id,
        product_global_id=product_gid, movement_type=movement_type,
        quantity_delta=delta, occurred_at_utc=operation.created_at_utc,
        metadata_json=dict(metadata, operation_public_id=operation.public_id,
                           command_id=operation.command_id, warehouse_global_id=warehouse_gid))


def create_recipe_version(session, company_id, user_id, branch_id, payload, command_id=None):
    """Create one authoritative recipe version without producing or consuming stock."""
    command = _uuid(command_id or payload.get("command_id"))
    previous = session.scalar(select(OnlineRecipeVersion).where(
        OnlineRecipeVersion.company_id == company_id,
        OnlineRecipeVersion.version_global_id == command))
    if previous:
        return previous, True
    finished = _product(session, company_id,
        _uuid(payload.get("finished_product_global_id"), "finished product"), True)
    mode = str(payload.get("mode") or "").upper()
    if mode not in {"BATCH", "MADE_TO_ORDER"}:
        raise ValueError("Recipe mode must be BATCH or MADE_TO_ORDER")
    recipe_gid = (_uuid(payload.get("recipe_global_id"), "recipe identity")
                  if payload.get("recipe_global_id") else str(uuid.uuid4()))
    current = session.scalar(select(OnlineRecipeVersion).where(
        OnlineRecipeVersion.company_id == company_id,
        OnlineRecipeVersion.recipe_global_id == recipe_gid,
        OnlineRecipeVersion.is_current.is_(True)).with_for_update())
    number = (current.version_number + 1) if current else 1
    ingredients = payload.get("ingredients") or []
    if not ingredients:
        raise ValueError("At least one recipe ingredient is required")
    name = str(payload.get("name") or "").strip()[:250]
    if not name:
        raise ValueError("Recipe name is required")
    yield_qty = _qty(payload.get("yield_quantity"), "yield quantity")
    yield_uom = _uuid(payload.get("yield_uom_global_id"), "yield UOM")
    parsed=[]; cost=Decimal("0"); seen=set()
    for sequence, item in enumerate(ingredients, 1):
        gid=_uuid(item.get("product_global_id"), "ingredient product")
        if gid in seen: raise ValueError("An ingredient may appear only once in a recipe")
        seen.add(gid); product=_product(session,company_id,gid,True)
        amount=_qty(item.get("quantity"),"ingredient quantity")
        uom=_uuid(item.get("uom_global_id"),"ingredient UOM")
        factor=Decimal("1"); base_uom=(product.attributes or {}).get("base_uom_global_id")
        if base_uom and base_uom != uom:
            conversion=session.scalar(select(RestaurantUomConversionProjection).where(
                RestaurantUomConversionProjection.company_id==company_id,
                RestaurantUomConversionProjection.branch_id==branch_id,
                RestaurantUomConversionProjection.from_uom_global_id==uom,
                RestaurantUomConversionProjection.to_uom_global_id==base_uom,
                or_(RestaurantUomConversionProjection.product_global_id==gid,
                    RestaurantUomConversionProjection.product_global_id.is_(None)),
                RestaurantUomConversionProjection.is_active.is_(True)))
            if not conversion: raise ValueError("No active UOM conversion exists for "+product.name)
            factor=Decimal(conversion.factor)
        stock_qty=(amount*factor).quantize(QTY)
        unit_cost=Decimal(str((product.attributes or {}).get("cost_price") or
                              (product.attributes or {}).get("purchase_price") or 0))
        cost += stock_qty*unit_cost
        parsed.append((sequence,gid,amount,uom,stock_qty,unit_cost))
    if current: current.is_current=False
    finished.attributes=dict(finished.attributes or {},inventory_mode=mode)
    stamp=now_utc()
    version=OnlineRecipeVersion(company_id=company_id,branch_id=branch_id,
        recipe_global_id=recipe_gid,version_global_id=command,version_number=number,
        name=name,finished_product_global_id=finished.global_id,yield_quantity=yield_qty,
        yield_uom_global_id=yield_uom,mode=mode,calculated_cost=cost.quantize(Decimal("0.01")),
        is_current=True,is_active=bool(payload.get("is_active",True)),
        created_by_user_id=user_id,created_at_utc=stamp)
    session.add(version);session.flush()
    for values in parsed:
        session.add(OnlineRecipeVersionIngredient(recipe_version_id=version.id,sequence=values[0],
            product_global_id=values[1],quantity=values[2],uom_global_id=values[3],
            stock_quantity=values[4],unit_cost=values[5]))
    projection=session.scalar(select(RestaurantRecipeConfigProjection).where(
        RestaurantRecipeConfigProjection.company_id==company_id,
        RestaurantRecipeConfigProjection.recipe_global_id==recipe_gid).with_for_update())
    if not projection:
        projection=RestaurantRecipeConfigProjection(company_id=company_id,branch_id=branch_id,
            recipe_global_id=recipe_gid,name=name,finished_product_global_id=finished.global_id,
            yield_quantity=str(yield_qty),yield_uom_global_id=yield_uom,mode=mode,
            is_active=version.is_active,revision_updated_at_utc=stamp,revision_event_id=command,
            created_at_utc=stamp,updated_at_utc=stamp)
        session.add(projection);session.flush()
    projection.branch_id=branch_id;projection.name=name
    projection.finished_product_global_id=finished.global_id
    projection.yield_quantity=str(yield_qty);projection.yield_uom_global_id=yield_uom
    projection.mode=mode;projection.is_active=version.is_active
    projection.revision_updated_at_utc=stamp;projection.revision_event_id=command
    projection.updated_at_utc=stamp
    session.query(RestaurantRecipeConfigIngredientProjection).filter_by(
        recipe_projection_id=projection.id).delete(synchronize_session=False)
    for values in parsed:
        session.add(RestaurantRecipeConfigIngredientProjection(recipe_projection_id=projection.id,
            sequence=values[0],product_global_id=values[1],quantity=str(values[4]),
            uom_global_id=values[3]))
    return version, False


def register_restaurant_operations_routes(app, db, branch_ids, login_required):
    def write_required(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.web_user.role not in {"OWNER", "ADMIN", "MANAGER"}: abort(403)
            return view(*args, **kwargs)
        return wrapped

    def fail(exc):
        db().rollback()
        return jsonify(error=str(getattr(exc, "orig", exc))), 422

    def duplicate(command_id):
        return db().scalar(select(OnlineInventoryOperation).where(
            OnlineInventoryOperation.company_id == g.web_user.company_id,
            OnlineInventoryOperation.command_id == command_id))

    @app.get("/restaurant/operations")
    @login_required
    def restaurant_operations_page():
        allowed = branch_ids(g.web_user)
        recipes = db().scalars(select(OnlineRecipeVersion).where(OnlineRecipeVersion.company_id == g.web_user.company_id,
            OnlineRecipeVersion.branch_id.in_(allowed)).order_by(OnlineRecipeVersion.id.desc())).all()
        warehouses = db().scalars(select(RestaurantWarehouseConfigProjection).where(
            RestaurantWarehouseConfigProjection.company_id == g.web_user.company_id,
            RestaurantWarehouseConfigProjection.branch_id.in_(allowed), RestaurantWarehouseConfigProjection.is_active.is_(True)).order_by(RestaurantWarehouseConfigProjection.name)).all()
        def recent(*filters):
            return db().scalars(select(OnlineInventoryOperation).where(OnlineInventoryOperation.company_id == g.web_user.company_id,
                OnlineInventoryOperation.branch_id.in_(allowed), *filters).order_by(OnlineInventoryOperation.id.desc()).limit(100)).all()
        # Loaded separately so frequent stock entries never push production out of view.
        production_history = recent(OnlineInventoryOperation.operation_type == "PRODUCTION")
        stock_history = recent(OnlineInventoryOperation.operation_type != "PRODUCTION")
        products=db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.branch_id.in_(allowed),MasterProjection.entity_type=="PRODUCT",MasterProjection.is_active.is_(True)).order_by(MasterProjection.name)).all()
        uoms=db().scalars(select(RestaurantUomConfigProjection).where(RestaurantUomConfigProjection.company_id==g.web_user.company_id,
            RestaurantUomConfigProjection.branch_id.in_(allowed),RestaurantUomConfigProjection.is_active.is_(True)).order_by(RestaurantUomConfigProjection.name)).all()
        branches=db().scalars(select(Branch).where(Branch.id.in_(allowed),Branch.is_active.is_(True)).order_by(Branch.name)).all()
        recipe_data={}
        for recipe in recipes:
            if not recipe.is_current:
                continue
            ingredients=db().scalars(select(OnlineRecipeVersionIngredient).where(OnlineRecipeVersionIngredient.recipe_version_id==recipe.id).order_by(OnlineRecipeVersionIngredient.sequence)).all()
            recipe_data[recipe.recipe_global_id]={"recipe_global_id":recipe.recipe_global_id,"version_global_id":recipe.version_global_id,"version_number":recipe.version_number,"name":recipe.name,"branch_id":recipe.branch_id,
                "finished_product_global_id":recipe.finished_product_global_id,"yield_quantity":str(recipe.yield_quantity),"yield_uom_global_id":recipe.yield_uom_global_id,
                "mode":recipe.mode,"ingredients":[{"product_global_id":x.product_global_id,"quantity":str(x.quantity),"uom_global_id":x.uom_global_id} for x in ingredients]}
        warehouse_names={row.warehouse_global_id:row.name for row in warehouses}
        # Includes archived items, so history and older recipes keep their names.
        product_names=dict(db().execute(select(MasterProjection.global_id,MasterProjection.name).where(
            MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT")).all())
        warehouse_branches=[row.branch_id for row in warehouses]
        can_write=g.web_user.role in {"OWNER","ADMIN","MANAGER"} and g.web_user.permission_preset not in {"ACCOUNTANT","READ_ONLY","CASHIER"}
        return render_template("restaurant_operations.html", recipes=recipes, warehouses=warehouses, warehouse_names=warehouse_names,
            production_history=production_history,stock_history=stock_history,products=products,product_names=product_names,
            branches=branches,branch_names={row.id:row.name for row in branches},uoms=uoms,recipe_data=recipe_data,can_write=can_write,
            recipe_names={row.version_global_id:row for row in recipes},
            can_move_stock=any(warehouse_branches.count(branch)>1 for branch in set(warehouse_branches)))

    @app.post("/api/restaurant/warehouses")
    @write_required
    def create_warehouse():
        try:
            p = request.get_json() or {}; command = _uuid(p.get("command_id")); branch = int(p.get("branch_id"))
            if branch not in branch_ids(g.web_user): abort(403)
            prior = db().scalar(select(RestaurantWarehouseConfigProjection).where(RestaurantWarehouseConfigProjection.company_id == g.web_user.company_id,
                RestaurantWarehouseConfigProjection.revision_event_id == command))
            if prior: return jsonify(id=prior.id, warehouse_global_id=prior.warehouse_global_id, already_completed=True)
            name = str(p.get("name") or "").strip()[:200]; code = str(p.get("code") or "").strip().upper()[:20]
            if not name or not code: raise ValueError("Warehouse name and code are required")
            if p.get("is_default"):
                for row in db().scalars(select(RestaurantWarehouseConfigProjection).where(RestaurantWarehouseConfigProjection.company_id == g.web_user.company_id,
                    RestaurantWarehouseConfigProjection.branch_id == branch, RestaurantWarehouseConfigProjection.is_default.is_(True)).with_for_update()): row.is_default = False
            gid = str(uuid.uuid4()); stamp = now_utc()
            row = RestaurantWarehouseConfigProjection(company_id=g.web_user.company_id, branch_id=branch, warehouse_global_id=gid,
                name=name, code=code, is_active=True, is_default=bool(p.get("is_default")), revision_updated_at_utc=stamp,
                revision_event_id=command, created_at_utc=stamp, updated_at_utc=stamp)
            db().add(row); db().commit(); return jsonify(id=row.id, warehouse_global_id=gid, already_completed=False), 201
        except (ValueError, IntegrityError) as exc: return fail(exc)

    @app.post("/api/restaurant/uoms")
    @write_required
    def create_uom():
        try:
            p = request.get_json() or {}; command = _uuid(p.get("command_id")); branch = int(p.get("branch_id"))
            if branch not in branch_ids(g.web_user): abort(403)
            prior = db().scalar(select(RestaurantUomConfigProjection).where(RestaurantUomConfigProjection.company_id == g.web_user.company_id,
                RestaurantUomConfigProjection.revision_event_id == command))
            if prior: return jsonify(id=prior.id, uom_global_id=prior.uom_global_id, already_completed=True)
            name = str(p.get("name") or "").strip()[:120]; code = str(p.get("code") or "").strip().upper()[:80]
            dimension = str(p.get("dimension") or "").strip().upper()
            if not name or not code: raise ValueError("Unit name and short code are required")
            if dimension not in {"COUNT", "WEIGHT", "VOLUME", "LENGTH"}: raise ValueError("Choose what the unit measures")
            if db().scalar(select(RestaurantUomConfigProjection.id).where(RestaurantUomConfigProjection.company_id == g.web_user.company_id,
                RestaurantUomConfigProjection.branch_id == branch, func.lower(RestaurantUomConfigProjection.code) == code.lower()).limit(1)):
                raise ValueError("A unit with this short code already exists")
            gid = str(uuid.uuid4()); stamp = now_utc()
            row = RestaurantUomConfigProjection(company_id=g.web_user.company_id, branch_id=branch, uom_global_id=gid,
                name=name, code=code, dimension=dimension, is_active=True, revision_updated_at_utc=stamp,
                revision_event_id=command, created_at_utc=stamp, updated_at_utc=stamp)
            db().add(row); db().commit(); return jsonify(id=row.id, uom_global_id=gid, already_completed=False), 201
        except (TypeError, ValueError, IntegrityError) as exc: return fail(exc)

    @app.post("/api/restaurant/recipes")
    @write_required
    def save_recipe():
        try:
            p = request.get_json() or {}; command = _uuid(p.get("command_id")); branch = int(p.get("branch_id"))
            if branch not in branch_ids(g.web_user): abort(403)
            version, duplicate = create_recipe_version(db(), g.web_user.company_id,
                g.web_user.id, branch, p, command)
            if not duplicate: db().commit()
            return jsonify(id=version.id,recipe_global_id=version.recipe_global_id,
                version=version.version_number,calculated_cost=str(version.calculated_cost),
                already_completed=duplicate), (200 if duplicate else 201)
        except (ValueError, InvalidOperation, IntegrityError) as exc: return fail(exc)

    def perform(operation_type, builder):
        p=request.get_json() or {}; command=_uuid(p.get("command_id")); prior=duplicate(command)
        if prior:return jsonify(id=prior.id,public_id=prior.public_id,already_completed=True)
        branch=int(p.get("branch_id"));
        if branch not in branch_ids(g.web_user):abort(403)
        prefixes={"PRODUCTION":"PROD-","WASTAGE":"WST-","TRANSFER":"TRF-","DAMAGE":"DMG-","PHYSICAL_COUNT":"CNT-"}
        reference=str(p.get("reference") or "").strip()[:100] or next_document_number(
            db(),g.web_user.company_id,branch,operation_type,prefixes.get(operation_type,"OP-"))
        operation=OnlineInventoryOperation(company_id=g.web_user.company_id,branch_id=branch,public_id=str(uuid.uuid4()),command_id=command,
            operation_type=operation_type,reference=reference,payload={},created_by_user_id=g.web_user.id,created_at_utc=now_utc())
        db().add(operation);db().flush();builder(p,operation);db().commit()
        return jsonify(id=operation.id,public_id=operation.public_id,already_completed=False),201

    @app.post("/api/restaurant/production")
    @write_required
    def production():
        try:
            def build(p,op):
                warehouse=_warehouse(db(),g.web_user.company_id,branch_ids(g.web_user),_uuid(p.get("warehouse_global_id"),"warehouse"),True)
                recipe=db().scalar(select(OnlineRecipeVersion).where(OnlineRecipeVersion.company_id==g.web_user.company_id,
                    OnlineRecipeVersion.version_global_id==_uuid(p.get("recipe_version_global_id"),"recipe version"),OnlineRecipeVersion.is_active.is_(True)).with_for_update())
                if not recipe:raise ValueError("Recipe version is not available")
                if recipe.mode!="BATCH":raise ValueError("Made-to-order recipes consume ingredients at placement, not production")
                batches=_qty(p.get("batches"),"batch count");ingredients=db().scalars(select(OnlineRecipeVersionIngredient).where(OnlineRecipeVersionIngredient.recipe_version_id==recipe.id).order_by(OnlineRecipeVersionIngredient.product_global_id)).all()
                totals={}
                for row in ingredients:totals[row.product_global_id]=totals.get(row.product_global_id,Decimal("0"))+Decimal(row.stock_quantity)*batches
                for gid in sorted(totals):
                    _product(db(),g.web_user.company_id,gid,True)
                    if warehouse_stock(db(),g.web_user.company_id,op.branch_id,warehouse,gid)<totals[gid]:raise ValueError("Insufficient ingredient stock")
                op.source_warehouse_global_id=warehouse.warehouse_global_id;op.destination_warehouse_global_id=warehouse.warehouse_global_id;op.recipe_version_global_id=recipe.version_global_id
                op.payload={"recipe_global_id":recipe.recipe_global_id,"recipe_version_global_id":recipe.version_global_id,"version_number":recipe.version_number,"batches":str(batches),"yield_quantity":str(Decimal(recipe.yield_quantity)*batches)}
                for gid,quantity in totals.items():db().add(_movement(op,warehouse.warehouse_global_id,gid,"PRODUCTION_CONSUMPTION",-quantity,op.payload))
                db().add(_movement(op,warehouse.warehouse_global_id,recipe.finished_product_global_id,"PRODUCTION_OUTPUT",Decimal(recipe.yield_quantity)*batches,op.payload))
            return perform("PRODUCTION",build)
        except (ValueError,IntegrityError) as exc:return fail(exc)

    @app.post("/api/restaurant/wastage")
    @write_required
    def wastage():
        try:
            def build(p,op):
                wh=_warehouse(db(),g.web_user.company_id,branch_ids(g.web_user),_uuid(p.get("warehouse_global_id"),"warehouse"),True);gid=_uuid(p.get("product_global_id"),"product");qty=_qty(p.get("quantity"));_product(db(),g.web_user.company_id,gid,True)
                if warehouse_stock(db(),g.web_user.company_id,op.branch_id,wh,gid)<qty:raise ValueError("Insufficient stock for wastage")
                op.source_warehouse_global_id=wh.warehouse_global_id;op.payload={"product_global_id":gid,"quantity":str(qty),"reason":str(p.get("reason") or "")[:300]};db().add(_movement(op,wh.warehouse_global_id,gid,"WASTAGE",-qty,op.payload))
            return perform("WASTAGE",build)
        except (ValueError,IntegrityError) as exc:return fail(exc)

    @app.post("/api/restaurant/transfers")
    @write_required
    def transfer():
        try:
            def build(p,op):
                source=_warehouse(db(),g.web_user.company_id,branch_ids(g.web_user),_uuid(p.get("source_warehouse_global_id"),"source warehouse"),True);destination=_warehouse(db(),g.web_user.company_id,branch_ids(g.web_user),_uuid(p.get("destination_warehouse_global_id"),"destination warehouse"),True)
                if source.warehouse_global_id==destination.warehouse_global_id:raise ValueError("Source and destination warehouses must differ")
                gid=_uuid(p.get("product_global_id"),"product");qty=_qty(p.get("quantity"));_product(db(),g.web_user.company_id,gid,True)
                if warehouse_stock(db(),g.web_user.company_id,op.branch_id,source,gid)<qty:raise ValueError("Insufficient source stock")
                op.source_warehouse_global_id=source.warehouse_global_id;op.destination_warehouse_global_id=destination.warehouse_global_id;op.payload={"product_global_id":gid,"quantity":str(qty)}
                db().add_all([_movement(op,source.warehouse_global_id,gid,"TRANSFER_OUT",-qty,op.payload),_movement(op,destination.warehouse_global_id,gid,"TRANSFER_IN",qty,op.payload)])
            return perform("TRANSFER",build)
        except (ValueError,IntegrityError) as exc:return fail(exc)

    @app.post("/api/restaurant/stock-adjustments")
    @write_required
    def stock_adjustment():
        try:
            kind=str((request.get_json() or {}).get("kind") or "").upper()
            if kind not in {"DAMAGE","PHYSICAL_COUNT"}:raise ValueError("Adjustment kind must be DAMAGE or PHYSICAL_COUNT")
            def build(p,op):
                wh=_warehouse(db(),g.web_user.company_id,branch_ids(g.web_user),_uuid(p.get("warehouse_global_id"),"warehouse"),True);gid=_uuid(p.get("product_global_id"),"product");_product(db(),g.web_user.company_id,gid,True);current=warehouse_stock(db(),g.web_user.company_id,op.branch_id,wh,gid)
                if kind=="DAMAGE":
                    qty=_qty(p.get("quantity"));delta=-qty
                    if current<qty:raise ValueError("Insufficient stock for damage")
                else:
                    counted=_qty(p.get("counted_quantity"),"counted quantity",False);delta=(counted-current).quantize(QTY)
                op.source_warehouse_global_id=wh.warehouse_global_id;op.payload={"product_global_id":gid,"previous_quantity":str(current),"quantity_delta":str(delta),"reason":str(p.get("reason") or "")[:300]}
                if delta:db().add(_movement(op,wh.warehouse_global_id,gid,kind,delta,op.payload))
            return perform(kind,build)
        except (ValueError,IntegrityError) as exc:return fail(exc)

    @app.get("/api/restaurant/warehouse-stock")
    @login_required
    def warehouse_stock_api():
        wh=_warehouse(db(),g.web_user.company_id,branch_ids(g.web_user),request.args.get("warehouse_global_id"));scope=StockMovement.warehouse_global_id==wh.warehouse_global_id
        if wh.is_default:scope=or_(scope,StockMovement.warehouse_global_id.is_(None))
        rows=db().execute(select(StockMovement.product_global_id,func.sum(StockMovement.quantity_delta)).where(StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id==wh.branch_id,scope).group_by(StockMovement.product_global_id)).all();items=[]
        for gid,quantity in rows:
            try:product=_product(db(),g.web_user.company_id,gid)
            except ValueError:continue  # Archived items must not stop the rest from loading
            minimum=Decimal(str((product.attributes or {}).get("min_stock") or 0));amount=Decimal(quantity or 0);items.append({"product_global_id":gid,"product_name":product.name,"quantity":str(amount),"status":"OUT" if amount<=0 else ("LOW" if amount<=minimum else "IN_STOCK")})
        return jsonify(items=items)

    @app.get("/api/restaurant/stock-history")
    @login_required
    def restaurant_stock_history():
        allowed=branch_ids(g.web_user);query=select(StockMovement).where(StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id.in_(allowed))
        if request.args.get("warehouse_global_id"):query=query.where(StockMovement.warehouse_global_id==request.args["warehouse_global_id"])
        if request.args.get("product_global_id"):query=query.where(StockMovement.product_global_id==request.args["product_global_id"])
        rows=db().scalars(query.order_by(StockMovement.occurred_at_utc.desc(),StockMovement.id.desc()).limit(500)).all()
        return jsonify(items=[{"id":r.id,"date":r.occurred_at_utc.isoformat(),"warehouse_global_id":r.warehouse_global_id,"product_global_id":r.product_global_id,"movement_type":r.movement_type,"quantity_delta":str(r.quantity_delta),"metadata":r.metadata_json} for r in rows])

    @app.get("/api/restaurant/operations-report")
    @login_required
    def operations_report():
        allowed=branch_ids(g.web_user);rows=db().execute(select(OnlineInventoryOperation.operation_type,func.count(),func.min(OnlineInventoryOperation.created_at_utc),func.max(OnlineInventoryOperation.created_at_utc)).where(OnlineInventoryOperation.company_id==g.web_user.company_id,OnlineInventoryOperation.branch_id.in_(allowed)).group_by(OnlineInventoryOperation.operation_type)).all()
        movements=db().execute(select(StockMovement.movement_type,func.sum(StockMovement.quantity_delta)).where(StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id.in_(allowed),StockMovement.movement_type.in_(["DINE_PLACEMENT","DINE_MTO_CONSUMPTION","PRODUCTION_CONSUMPTION","PRODUCTION_OUTPUT","WASTAGE","DAMAGE","PHYSICAL_COUNT","TRANSFER_IN","TRANSFER_OUT"])).group_by(StockMovement.movement_type)).all()
        return jsonify(operations=[{"type":r[0],"count":r[1]} for r in rows],stock_effects=[{"type":r[0],"quantity":str(r[1])} for r in movements])
