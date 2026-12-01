"""Operational, tenant-scoped Cloud inventory routes and movement-ledger writes."""

import csv
import io
import json
import math
import os
import uuid
from datetime import datetime, time, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from flask import Response, abort, flash, g, jsonify, make_response, redirect, render_template, request, send_file, url_for
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from .models import (Branch, FinancialLine, InventoryAudit, InventoryCategory, MasterProjection,
                     ProductBarcode, StockMovement, now_utc)

WRITE_ROLES = {"OWNER", "ADMIN", "MANAGER"}
ADJUSTMENT_REASONS = {"PHYSICAL_COUNT", "DAMAGED", "EXPIRED", "LOST", "FOUND", "DATA_CORRECTION", "OTHER"}


def _decimal(value, label, minimum=Decimal("0")):
    try: result = Decimal(str(value or "0"))
    except (InvalidOperation, TypeError, ValueError): raise ValueError(f"Invalid {label}")
    if not result.is_finite() or result < minimum: raise ValueError(f"Invalid {label}")
    return result


def _quantity(value, label="quantity", allow_zero=True):
    result = _decimal(value, label)
    if not allow_zero and result <= 0: raise ValueError(f"{label.title()} must be greater than zero")
    if result > 100000000: raise ValueError(f"Invalid {label}")
    return result


def register_inventory_routes(app, db, branch_ids, login_required):
    def image_root():
        return Path(os.environ.get("KAANIX_UPLOAD_DIR",str(Path(app.instance_path)/"kaanix-uploads")))
    def image_path(product,ext):
        return image_root()/str(product.company_id)/"products"/(product.global_id+"."+ext)
    def image_upload(upload):
        if not upload or not upload.filename:return None
        # The browser-provided filename is deliberately never used for storage.
        raw=upload.read(5*1024*1024+1)
        if not raw or len(raw)>5*1024*1024:raise ValueError("Product image must not exceed 5 MiB")
        try:
            source=Image.open(io.BytesIO(raw));source.verify();source=Image.open(io.BytesIO(raw));source.load()
            if source.width<1 or source.height<1 or source.width*source.height>20_000_000:raise ValueError("Product image dimensions are invalid")
            fmt=(source.format or "").upper();ext={"PNG":"png","JPEG":"jpg","WEBP":"webp"}.get(fmt)
            if not ext:raise ValueError("Product image must be a valid PNG, JPG, or WebP image")
            source.thumbnail((1200,1200));output=io.BytesIO()
            if ext=="jpg":source.convert("RGB").save(output,"JPEG",quality=86,optimize=True)
            elif ext=="png":source.save(output,"PNG",optimize=True)
            else:source.save(output,"WEBP",quality=86,method=4)
            data=output.getvalue()
            if len(data)>5*1024*1024:raise ValueError("Optimized product image exceeds 5 MiB")
            return ext,data
        except (UnidentifiedImageError,OSError,ValueError) as exc:
            if isinstance(exc,ValueError):raise
            raise ValueError("Product image must be a valid PNG, JPG, or WebP image") from exc
    def store_image(product,payload):
        ext,data=payload;attrs=dict(product.attributes or {});old=attrs.get("image_ext","")
        folder=image_path(product,ext).parent;folder.mkdir(parents=True,exist_ok=True)
        temporary=folder/(product.global_id+"."+uuid.uuid4().hex+".tmp");temporary.write_bytes(data)
        os.replace(temporary,image_path(product,ext))
        if old and old!=ext:
            stale=image_path(product,old)
            if stale.is_file():stale.unlink()
        attrs["image_ext"]=ext;attrs["image_version"]=uuid.uuid4().hex[:12];product.attributes=attrs
        audit("PRODUCT_IMAGE_REPLACED" if old else "PRODUCT_IMAGE_ADDED",product,details={"format":ext,"bytes":len(data)})
    def remove_image(product):
        attrs=dict(product.attributes or {});old=attrs.pop("image_ext","");attrs.pop("image_version",None)
        if old:
            path=image_path(product,old)
            if path.is_file():path.unlink()
            product.attributes=attrs;audit("PRODUCT_IMAGE_REMOVED",product,details={"format":old})
    def page_window(total):
        requested=request.args.get("per_page",25,type=int);per_page=requested if requested in {25,50,100} else 25
        pages=max(1,math.ceil(total/per_page));page=min(max(1,request.args.get("page",1,type=int)),pages)
        return {"page":page,"pages":pages,"total":total,"per_page":per_page,
            "first":(page-1)*per_page+1 if total else 0,"last":min(page*per_page,total)}
    def write_required(view):
        from functools import wraps
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.web_user.role not in WRITE_ROLES: abort(403)
            return view(*args, **kwargs)
        return wrapped

    def allowed_branches():
        ids = branch_ids(g.web_user)
        return db().scalars(select(Branch).where(Branch.company_id == g.web_user.company_id,
            Branch.id.in_(ids)).order_by(Branch.name)).all()

    def permitted_branch(raw):
        try: branch_id = int(raw)
        except (TypeError, ValueError): abort(422, "Valid branch required")
        if branch_id not in branch_ids(g.web_user): abort(403)
        return branch_id

    def product_by_id(row_id, active=None, lock=False):
        filters = [MasterProjection.id == row_id, MasterProjection.company_id == g.web_user.company_id,
                   MasterProjection.entity_type == "PRODUCT"]
        if active is not None: filters.append(MasterProjection.is_active.is_(active))
        statement=select(MasterProjection).where(*filters)
        row = db().scalar(statement.with_for_update() if lock else statement)
        if not row: abort(404)
        return row

    def audit(action, entity, branch_id=None, details=None):
        db().add(InventoryAudit(company_id=g.web_user.company_id, branch_id=branch_id,
            user_id=g.web_user.id, action=action, entity_type="PRODUCT" if isinstance(entity, MasterProjection) else "CATEGORY",
            entity_global_id=entity.global_id if isinstance(entity, MasterProjection) else str(entity.id),
            details=details or {}, created_at_utc=now_utc()))

    def category_name(raw, required=True):
        name=str(raw or "").strip()[:120]
        if not name and not required: return "General"
        category=db().scalar(select(InventoryCategory).where(InventoryCategory.company_id==g.web_user.company_id,
            func.lower(InventoryCategory.name)==name.lower(),InventoryCategory.is_active.is_(True)))
        if not category: raise ValueError("Select an active category")
        return category.name

    def barcode_available(code, excluding=None):
        code=str(code or "").strip()[:120]
        if not code:return ""
        if any(ord(character)<32 or ord(character)>126 for character in code):
            raise ValueError("Barcode must contain printable ASCII characters")
        registry=db().scalar(select(ProductBarcode).where(ProductBarcode.company_id==g.web_user.company_id,
            ProductBarcode.barcode==code,ProductBarcode.is_active.is_(True),
            ProductBarcode.product_global_id != (excluding or "")))
        legacy=db().scalar(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,
            MasterProjection.entity_type=="PRODUCT",MasterProjection.is_active.is_(True),
            MasterProjection.global_id != (excluding or ""),MasterProjection.attributes["barcode"].as_string()==code))
        if registry or legacy: raise ValueError("Barcode is already assigned to an active product")
        return code

    def set_barcode(product, code):
        row=db().scalar(select(ProductBarcode).where(ProductBarcode.company_id==g.web_user.company_id,
            ProductBarcode.product_global_id==product.global_id))
        if code:
            if row: row.barcode=code;row.is_active=product.is_active;row.updated_at_utc=now_utc()
            else: db().add(ProductBarcode(company_id=g.web_user.company_id,product_global_id=product.global_id,
                barcode=code,is_active=product.is_active,updated_at_utc=now_utc()))
        elif row: db().delete(row)

    def stock_for(gid, branch_id):
        return Decimal(str(db().scalar(select(func.coalesce(func.sum(StockMovement.quantity_delta),0)).where(
            StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id==branch_id,
            StockMovement.product_global_id==gid)) or 0))

    @app.get("/products")
    @login_required
    def products_page():
        # The navigation label is "All Items"; a clean visit must not silently
        # hide archived products. Explicit Active/Archived filters remain strict.
        if "active" not in request.args:
            args=request.args.to_dict(flat=True);args["active"]="all"
            return redirect(url_for("products_page",**args))
        branches=allowed_branches();ids=[x.id for x in branches]
        selected=request.args.get("branch_id",type=int) or (ids[0] if len(ids)==1 else 0)
        if selected and selected not in ids:abort(403)
        stock_scope=[StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id.in_([selected] if selected else ids)]
        stock_sub=select(StockMovement.product_global_id,func.coalesce(func.sum(StockMovement.quantity_delta),0).label("stock")).where(*stock_scope).group_by(StockMovement.product_global_id).subquery()
        stock_value=func.coalesce(stock_sub.c.stock,0)
        filters=[MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT"]
        q=request.args.get("q","").strip()[:120];category=request.args.get("category","").strip()[:120]
        active=request.args.get("active","active");status=request.args.get("stock_status","")
        if q:filters.append(or_(MasterProjection.name.ilike("%"+q+"%"),MasterProjection.attributes["barcode"].as_string().ilike("%"+q+"%"),MasterProjection.attributes["category"].as_string().ilike("%"+q+"%")))
        if category:filters.append(MasterProjection.attributes["category"].as_string()==category)
        if active=="active":filters.append(MasterProjection.is_active.is_(True))
        elif active=="archived":filters.append(MasterProjection.is_active.is_(False))
        low=func.coalesce(MasterProjection.attributes["low_stock_level"].as_float(),0)
        if status=="out":filters.append(stock_value<=0)
        elif status=="low":filters.extend((stock_value>0,stock_value<=low))
        stmt=select(MasterProjection,stock_value.label("stock")).outerjoin(stock_sub,stock_sub.c.product_global_id==MasterProjection.global_id).where(*filters)
        count_stmt=select(func.count()).select_from(stmt.subquery());total=int(db().scalar(count_stmt) or 0)
        result=page_window(total);rows=db().execute(stmt.order_by(MasterProjection.name,MasterProjection.id).limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all()
        categories=db().scalars(select(InventoryCategory).where(InventoryCategory.company_id==g.web_user.company_id).order_by(InventoryCategory.name)).all()
        all_products=db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,
            MasterProjection.entity_type=="PRODUCT",MasterProjection.is_active.is_(True))).all()
        stock_map=dict(db().execute(select(StockMovement.product_global_id,func.sum(StockMovement.quantity_delta)).where(*stock_scope).group_by(StockMovement.product_global_id)).all())
        summary={"active":len(all_products),"units":sum(Decimal(str(v or 0)) for v in stock_map.values()),
            "cost":sum(Decimal(str(stock_map.get(p.global_id,0) or 0))*Decimal(str((p.attributes or {}).get("purchase_price",0) or 0)) for p in all_products),
            "retail":sum(Decimal(str(stock_map.get(p.global_id,0) or 0))*Decimal(str((p.attributes or {}).get("selling_price",0) or 0)) for p in all_products)}
        summary["low"]=sum(1 for p in all_products if 0<Decimal(str(stock_map.get(p.global_id,0) or 0))<=Decimal(str((p.attributes or {}).get("low_stock_level",0) or 0)))
        summary["out"]=sum(1 for p in all_products if Decimal(str(stock_map.get(p.global_id,0) or 0))<=0)
        result.update(rows=rows)
        return render_template("inventory_products.html",result=result,branches=branches,selected_branch=selected,
            categories=categories,summary=summary,can_write=g.web_user.role in WRITE_ROLES)

    @app.route("/products/new",methods=["GET","POST"])
    @write_required
    def product_create():
        branches=allowed_branches();categories=db().scalars(select(InventoryCategory).where(
            InventoryCategory.company_id==g.web_user.company_id,InventoryCategory.is_active.is_(True)).order_by(InventoryCategory.name)).all()
        if request.method=="GET":return render_template("inventory_product_form.html",product=None,branches=branches,categories=categories)
        try:
            image=image_upload(request.files.get("product_image"))
            name=request.form.get("name","").strip()[:250]
            if not name:raise ValueError("Product name is required")
            branch_id=permitted_branch(request.form.get("branch_id"));category=category_name(request.form.get("category"))
            barcode=barcode_available(request.form.get("barcode"));purchase=_decimal(request.form.get("purchase_price"),"purchase price")
            selling=_decimal(request.form.get("selling_price"),"selling price");low=_quantity(request.form.get("low_stock_level"),"low stock level")
            opening=_quantity(request.form.get("opening_stock"),"opening stock")
            inventory_mode=str(request.form.get("inventory_mode") or "STANDARD").upper()
            if inventory_mode not in {"STANDARD","BATCH_PRODUCED","MADE_TO_ORDER"}:raise ValueError("Invalid inventory mode")
            gid=str(uuid.uuid4());attrs={"barcode":barcode,"category":category,"purchase_price":str(purchase),
                "selling_price":str(selling),"low_stock_level":str(low),"inventory_mode":inventory_mode,
                "is_menu_item":request.form.get("is_menu_item")=="1",
                "is_kitchen_item":request.form.get("is_kitchen_item")=="1","source":"CLOUD_INVENTORY"}
            product=MasterProjection(company_id=g.web_user.company_id,branch_id=branch_id,entity_type="PRODUCT",
                global_id=gid,name=name,attributes=attrs,is_active=request.form.get("is_active")=="1",updated_at_utc=now_utc())
            db().add(product);db().flush();set_barcode(product,barcode)
            if opening:
                db().add(StockMovement(company_id=g.web_user.company_id,branch_id=branch_id,event_id=str(uuid.uuid4()),
                    product_global_id=gid,movement_type="OPENING_STOCK",quantity_delta=opening,occurred_at_utc=now_utc(),
                    metadata_json={"source":"CLOUD_INVENTORY","user_id":g.web_user.id,"reason":"Initial opening stock","unit_cost":str(purchase)}))
            audit("PRODUCT_CREATED",product,branch_id,{"opening_stock":str(opening),"attributes":attrs});db().commit()
            if image:
                store_image(product,image);db().commit()
            flash("Product created and opening stock recorded.","success");return redirect(url_for("product_detail",row_id=product.id))
        except (ValueError,IntegrityError) as exc:
            db().rollback();flash(str(getattr(exc,"orig",exc)),"error");return render_template("inventory_product_form.html",product=None,branches=branches,categories=categories),422

    @app.route("/products/<int:row_id>/edit",methods=["GET","POST"])
    @write_required
    def product_edit(row_id):
        product=product_by_id(row_id);branches=allowed_branches();categories=db().scalars(select(InventoryCategory).where(
            InventoryCategory.company_id==g.web_user.company_id,InventoryCategory.is_active.is_(True)).order_by(InventoryCategory.name)).all()
        if request.method=="GET":return render_template("inventory_product_form.html",product=product,branches=branches,categories=categories)
        try:
            image=image_upload(request.files.get("product_image"));remove=request.form.get("remove_image")=="1"
            name=request.form.get("name","").strip()[:250]
            if not name:raise ValueError("Product name is required")
            category=category_name(request.form.get("category"));barcode=barcode_available(request.form.get("barcode"),product.global_id)
            before={"name":product.name,"attributes":dict(product.attributes or {})};attrs=dict(product.attributes or {})
            attrs.update(barcode=barcode,category=category,purchase_price=str(_decimal(request.form.get("purchase_price"),"purchase price")),
                selling_price=str(_decimal(request.form.get("selling_price"),"selling price")),
                low_stock_level=str(_quantity(request.form.get("low_stock_level"),"low stock level")))
            inventory_mode=str(request.form.get("inventory_mode") or attrs.get("inventory_mode") or "STANDARD").upper()
            if inventory_mode not in {"STANDARD","BATCH_PRODUCED","MADE_TO_ORDER"}:raise ValueError("Invalid inventory mode")
            attrs.update(inventory_mode=inventory_mode,is_menu_item=request.form.get("is_menu_item")=="1",
                is_kitchen_item=request.form.get("is_kitchen_item")=="1")
            product.name=name;product.attributes=attrs;product.updated_at_utc=now_utc();set_barcode(product,barcode)
            audit("PRODUCT_EDITED",product,None,{"before":before,"after":{"name":name,"attributes":attrs}})
            if remove:remove_image(product)
            elif image:store_image(product,image)
            db().commit()
            flash("Product updated. Historical transaction prices were not changed.","success");return redirect(url_for("product_detail",row_id=row_id))
        except (ValueError,IntegrityError) as exc:
            db().rollback();flash(str(getattr(exc,"orig",exc)),"error");return render_template("inventory_product_form.html",product=product,branches=branches,categories=categories),422

    @app.post("/products/<int:row_id>/toggle")
    @write_required
    def product_toggle(row_id):
        product=product_by_id(row_id)
        try:
            if not product.is_active:barcode_available((product.attributes or {}).get("barcode",""),product.global_id)
            product.is_active=not product.is_active;product.updated_at_utc=now_utc()
            registry=db().scalar(select(ProductBarcode).where(ProductBarcode.company_id==g.web_user.company_id,
                ProductBarcode.product_global_id==product.global_id))
            if registry:registry.is_active=product.is_active;registry.updated_at_utc=now_utc()
            audit("PRODUCT_REACTIVATED" if product.is_active else "PRODUCT_ARCHIVED",product);db().commit()
            return redirect(url_for("products_page"))
        except ValueError as exc:db().rollback();flash(str(exc),"error");return redirect(url_for("product_detail",row_id=row_id))

    @app.get("/products/<int:row_id>")
    @login_required
    def product_detail(row_id):
        product=product_by_id(row_id);ids=branch_ids(g.web_user)
        branches=allowed_branches();stocks=dict(db().execute(select(StockMovement.branch_id,func.sum(StockMovement.quantity_delta)).where(
            StockMovement.company_id==g.web_user.company_id,StockMovement.product_global_id==product.global_id,
            StockMovement.branch_id.in_(ids)).group_by(StockMovement.branch_id)).all())
        movements=db().scalars(select(StockMovement).where(StockMovement.company_id==g.web_user.company_id,
            StockMovement.product_global_id==product.global_id,StockMovement.branch_id.in_(ids)).order_by(
            StockMovement.occurred_at_utc.desc(),StockMovement.id.desc()).limit(12)).all()
        sales=db().execute(select(FinancialLine).where(FinancialLine.company_id==g.web_user.company_id,
            FinancialLine.parent_type=="SALE",FinancialLine.product_global_id==product.global_id).order_by(FinancialLine.id.desc()).limit(8)).scalars().all()
        purchases=db().execute(select(FinancialLine).where(FinancialLine.company_id==g.web_user.company_id,
            FinancialLine.parent_type=="PURCHASE",FinancialLine.product_global_id==product.global_id).order_by(FinancialLine.id.desc()).limit(8)).scalars().all()
        return render_template("inventory_product_detail.html",product=product,branches=branches,stocks=stocks,
            movements=movements,sales=sales,purchases=purchases,can_write=g.web_user.role in WRITE_ROLES)

    @app.get("/products/<int:row_id>/image",endpoint="product_image")
    @login_required
    def product_image(row_id):
        product=product_by_id(row_id);ext=(product.attributes or {}).get("image_ext","")
        if ext not in {"png","jpg","webp"}:abort(404)
        path=image_path(product,ext)
        if not path.is_file():abort(404)
        return send_file(path,mimetype={"png":"image/png","jpg":"image/jpeg","webp":"image/webp"}[ext],max_age=86400,conditional=True)

    @app.post("/products/<int:row_id>/adjust")
    @write_required
    def stock_adjust(row_id):
        product=product_by_id(row_id,True,lock=True)
        try:
            branch_id=permitted_branch(request.form.get("branch_id"));quantity=_quantity(request.form.get("quantity"),allow_zero=False)
            direction=request.form.get("direction");reason=request.form.get("reason","")
            if direction not in {"INCREASE","DECREASE"}:raise ValueError("Select increase or decrease")
            if reason not in ADJUSTMENT_REASONS:raise ValueError("Adjustment reason is required")
            delta=quantity if direction=="INCREASE" else -quantity
            if stock_for(product.global_id,branch_id)+delta<0:raise ValueError("Adjustment cannot reduce stock below zero")
            movement=StockMovement(company_id=g.web_user.company_id,branch_id=branch_id,event_id=str(uuid.uuid4()),
                product_global_id=product.global_id,movement_type="ADJUSTMENT",quantity_delta=delta,occurred_at_utc=now_utc(),
                metadata_json={"source":"CLOUD_INVENTORY","user_id":g.web_user.id,"reason":reason,
                    "notes":request.form.get("notes","").strip()[:500]})
            db().add(movement);audit("STOCK_ADJUSTED",product,branch_id,{"delta":str(delta),"reason":reason});db().commit()
            flash("Stock adjustment recorded in movement history.","success");return redirect(url_for("product_detail",row_id=row_id))
        except ValueError as exc:db().rollback();flash(str(exc),"error");return redirect(url_for("product_detail",row_id=row_id))

    def create_category(raw):
        name=str(raw or "").strip()[:120]
        if not name:raise ValueError("Category name is required")
        existing=db().scalar(select(InventoryCategory).where(InventoryCategory.company_id==g.web_user.company_id,
            func.lower(InventoryCategory.name)==name.lower()))
        if existing:raise ValueError("Category already exists" if existing.is_active else "Category already exists but is archived")
        category=InventoryCategory(company_id=g.web_user.company_id,name=name,is_active=True,created_at_utc=now_utc(),updated_at_utc=now_utc())
        db().add(category)
        try:db().flush();audit("CATEGORY_CREATED",category,details={"name":name});db().commit()
        except IntegrityError as exc:db().rollback();raise ValueError("Category already exists") from exc
        return category

    @app.post("/api/categories")
    @write_required
    def category_quick_create():
        payload=request.get_json(silent=True)
        try:category=create_category(payload.get("name") if isinstance(payload,dict) else "")
        except ValueError as exc:return jsonify(error=str(exc)),422
        return jsonify(id=category.id,name=category.name),201

    @app.route("/categories",methods=["GET","POST"])
    @login_required
    def categories_page():
        if request.method=="POST":
            if g.web_user.role not in WRITE_ROLES:abort(403)
            try:create_category(request.form.get("name"))
            except ValueError as exc:abort(422,str(exc))
            return redirect(url_for("categories_page"))
        filters=[InventoryCategory.company_id==g.web_user.company_id];query=request.args.get("q","").strip()[:120];status=request.args.get("status","")
        if query:filters.append(InventoryCategory.name.ilike("%"+query+"%"))
        if status=="active":filters.append(InventoryCategory.is_active.is_(True))
        elif status=="archived":filters.append(InventoryCategory.is_active.is_(False))
        total=int(db().scalar(select(func.count()).select_from(InventoryCategory).where(*filters)) or 0);result=page_window(total)
        result["rows"]=db().scalars(select(InventoryCategory).where(*filters).order_by(InventoryCategory.name,InventoryCategory.id).limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all()
        return render_template("inventory_categories.html",result=result,can_write=g.web_user.role in WRITE_ROLES)

    @app.post("/categories/<int:category_id>/edit")
    @write_required
    def category_edit(category_id):
        category=db().scalar(select(InventoryCategory).where(InventoryCategory.id==category_id,InventoryCategory.company_id==g.web_user.company_id))
        if not category:abort(404)
        name=request.form.get("name","").strip()[:120]
        if not name:abort(422)
        if db().scalar(select(InventoryCategory.id).where(InventoryCategory.company_id==g.web_user.company_id,
                func.lower(InventoryCategory.name)==name.lower(),InventoryCategory.id!=category.id)):
            abort(422,"Category already exists")
        old=category.name;category.name=name;category.updated_at_utc=now_utc()
        products=db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,
            MasterProjection.entity_type=="PRODUCT",MasterProjection.attributes["category"].as_string()==old)).all()
        for product in products:attrs=dict(product.attributes or {});attrs["category"]=name;product.attributes=attrs;product.updated_at_utc=now_utc()
        try:audit("CATEGORY_RENAMED",category,details={"from":old,"to":name});db().commit()
        except IntegrityError:db().rollback();abort(422,"Category already exists")
        return redirect(url_for("categories_page"))

    @app.post("/categories/<int:category_id>/toggle")
    @write_required
    def category_toggle(category_id):
        category=db().scalar(select(InventoryCategory).where(InventoryCategory.id==category_id,InventoryCategory.company_id==g.web_user.company_id))
        if not category:abort(404)
        category.is_active=not category.is_active;category.updated_at_utc=now_utc();audit(
            "CATEGORY_REACTIVATED" if category.is_active else "CATEGORY_ARCHIVED",category);db().commit()
        return redirect(url_for("categories_page"))

    @app.get("/stock")
    @login_required
    def stock_page():
        ids=branch_ids(g.web_user);branch_id=request.args.get("branch_id",type=int)
        if branch_id and branch_id not in ids:abort(403)
        filters=[StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id.in_([branch_id] if branch_id else ids)]
        q=request.args.get("q","").strip()[:120];category=request.args.get("category","").strip()[:120]
        product_filters=[MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT"]
        if q:product_filters.append(or_(MasterProjection.name.ilike("%"+q+"%"),MasterProjection.attributes["barcode"].as_string().ilike("%"+q+"%"),MasterProjection.attributes["category"].as_string().ilike("%"+q+"%")))
        if category:product_filters.append(MasterProjection.attributes["category"].as_string()==category)
        stock_sub=select(StockMovement.product_global_id,StockMovement.branch_id,func.sum(StockMovement.quantity_delta).label("quantity"),func.max(StockMovement.occurred_at_utc).label("last_movement")).where(*filters).group_by(StockMovement.product_global_id,StockMovement.branch_id).subquery()
        stmt=select(MasterProjection,Branch,func.coalesce(stock_sub.c.quantity,0).label("quantity"),stock_sub.c.last_movement).join(Branch,Branch.company_id==MasterProjection.company_id).outerjoin(stock_sub,(stock_sub.c.product_global_id==MasterProjection.global_id)&(stock_sub.c.branch_id==Branch.id)).where(*product_filters,Branch.id.in_([branch_id] if branch_id else ids))
        status=request.args.get("status","");low=func.coalesce(MasterProjection.attributes["low_stock_level"].as_float(),0);qty=func.coalesce(stock_sub.c.quantity,0)
        if status=="low":stmt=stmt.where(qty>0,qty<=low)
        elif status=="out":stmt=stmt.where(qty<=0)
        total=int(db().scalar(select(func.count()).select_from(stmt.subquery())) or 0);result=page_window(total)
        rows=db().execute(stmt.order_by(MasterProjection.name,MasterProjection.id,Branch.name,Branch.id).limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all()
        categories=db().scalars(select(InventoryCategory).where(InventoryCategory.company_id==g.web_user.company_id).order_by(InventoryCategory.name)).all()
        result["rows"]=rows
        return render_template("inventory_stock.html",rows=rows,result=result,branches=allowed_branches(),categories=categories,status=status)

    @app.get("/stock/history")
    @login_required
    def stock_history():
        ids=branch_ids(g.web_user);filters=[StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id.in_(ids)]
        branch_id=request.args.get("branch_id",type=int);product_id=request.args.get("product_id",type=int);kind=request.args.get("movement_type","").strip()[:40]
        if branch_id:
            if branch_id not in ids:abort(403)
            filters.append(StockMovement.branch_id==branch_id)
        if kind:filters.append(StockMovement.movement_type==kind)
        if product_id:
            p=product_by_id(product_id);filters.append(StockMovement.product_global_id==p.global_id)
        for key,op in (("date_from",">="),("date_to","<=")):
            raw=request.args.get(key,"")
            if raw:
                try:
                    day=datetime.fromisoformat(raw).date();value=datetime.combine(day,time.min if op==">=" else time.max,tzinfo=timezone.utc)
                    filters.append(StockMovement.occurred_at_utc>=value if op==">=" else StockMovement.occurred_at_utc<=value)
                except ValueError:abort(422,"Invalid date")
        stmt=select(StockMovement,MasterProjection,Branch).join(MasterProjection,(MasterProjection.company_id==StockMovement.company_id)&(MasterProjection.global_id==StockMovement.product_global_id)&(MasterProjection.entity_type=="PRODUCT")).join(Branch,Branch.id==StockMovement.branch_id).where(*filters)
        q=request.args.get("q","").strip()[:120]
        if q:stmt=stmt.where(or_(MasterProjection.name.ilike("%"+q+"%"),MasterProjection.attributes["barcode"].as_string().ilike("%"+q+"%"),
            StockMovement.event_id.ilike("%"+q+"%"),StockMovement.metadata_json["document_number"].as_string().ilike("%"+q+"%"),
            StockMovement.metadata_json["sale_global_id"].as_string().ilike("%"+q+"%")))
        total=int(db().scalar(select(func.count()).select_from(stmt.subquery())) or 0);result=page_window(total)
        rows=db().execute(stmt.order_by(StockMovement.occurred_at_utc.desc(),StockMovement.id.desc()).limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all()
        keys={(movement.product_global_id,movement.branch_id) for movement,_product,_branch in rows}
        current={}
        if keys:
            gids={key[0] for key in keys};bids={key[1] for key in keys}
            current=dict(((gid,bid),qty) for gid,bid,qty in db().execute(select(StockMovement.product_global_id,
                StockMovement.branch_id,func.sum(StockMovement.quantity_delta)).where(
                StockMovement.company_id==g.web_user.company_id,StockMovement.product_global_id.in_(gids),
                StockMovement.branch_id.in_(bids)).group_by(StockMovement.product_global_id,StockMovement.branch_id)).all())
        products=db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT").order_by(MasterProjection.name).limit(1000)).all()
        result["rows"]=rows
        return render_template("inventory_history.html",rows=rows,current=current,result=result,branches=allowed_branches(),products=products)

    @app.get("/inventory/audit")
    @login_required
    def inventory_audit_page():
        filters=[InventoryAudit.company_id==g.web_user.company_id]
        ids=branch_ids(g.web_user);filters.append(or_(InventoryAudit.branch_id.is_(None),InventoryAudit.branch_id.in_(ids)))
        query=request.args.get("q","").strip()[:120];action=request.args.get("action","").strip()[:50]
        if query:filters.append(or_(InventoryAudit.action.ilike("%"+query+"%"),InventoryAudit.entity_global_id.ilike("%"+query+"%")))
        if action:filters.append(InventoryAudit.action==action)
        total=int(db().scalar(select(func.count()).select_from(InventoryAudit).where(*filters)) or 0);result=page_window(total)
        result["rows"]=db().scalars(select(InventoryAudit).where(*filters).order_by(InventoryAudit.created_at_utc.desc(),InventoryAudit.id.desc()).limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all()
        return render_template("inventory_audit.html",result=result)

    @app.get("/products/export.csv")
    @login_required
    def product_export():
        ids=branch_ids(g.web_user);branch_id=request.args.get("branch_id",type=int)
        if branch_id:
            if branch_id not in ids:abort(403)
            ids=[branch_id]
        filters=[MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT"]
        query=request.args.get("q","").strip()[:120];category=request.args.get("category","").strip()[:120];active=request.args.get("active","")
        if query:
            match="%"+query+"%";filters.append(or_(MasterProjection.name.ilike(match),MasterProjection.attributes["barcode"].as_string().ilike(match),MasterProjection.attributes["category"].as_string().ilike(match)))
        if category:filters.append(MasterProjection.attributes["category"].as_string()==category)
        if active=="active":filters.append(MasterProjection.is_active.is_(True))
        elif active=="archived":filters.append(MasterProjection.is_active.is_(False))
        products=db().scalars(select(MasterProjection).where(*filters).order_by(MasterProjection.name,MasterProjection.id)).all()
        branches=[branch for branch in allowed_branches() if branch.id in ids];stocks=dict(((gid,bid),qty) for gid,bid,qty in db().execute(select(StockMovement.product_global_id,StockMovement.branch_id,func.sum(StockMovement.quantity_delta)).where(StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id.in_(ids),StockMovement.product_global_id.in_([p.global_id for p in products])).group_by(StockMovement.product_global_id,StockMovement.branch_id)).all())
        stock_status=request.args.get("stock_status","")
        if stock_status:
            def status_match(product):
                quantity=sum(Decimal(str(stocks.get((product.global_id,b.id),0) or 0)) for b in branches)
                low=Decimal(str((product.attributes or {}).get("low_stock_level",0) or 0))
                return quantity<=0 if stock_status=="out" else 0<quantity<=low if stock_status=="low" else True
            products=[product for product in products if status_match(product)]
        out=io.StringIO();writer=csv.writer(out);writer.writerow(["Product","Category","Barcode","Purchase Price","Selling Price","Branch","Current Stock","Low Stock Level","Status"])
        for p in products:
            a=p.attributes or {}
            for b in branches:writer.writerow([p.name,a.get("category","General"),a.get("barcode",""),a.get("purchase_price",0),a.get("selling_price",0),b.name,stocks.get((p.global_id,b.id),0),a.get("low_stock_level",0),"Active" if p.is_active else "Archived"])
        return Response(out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=kaanix-products.csv"})

    @app.get("/products/import-template.csv")
    @login_required
    def product_import_template():
        return Response("Product Name,Category,Barcode,Purchase Price,Selling Price,Opening Stock,Low Stock Level,Branch,Active\r\n",
            mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=kaanix-product-import-template.csv"})

    @app.route("/products/import",methods=["GET","POST"])
    @write_required
    def product_import():
        if request.method=="GET":return render_template("inventory_import.html",preview=None)
        # The Products popup asks for JSON; the standalone page keeps its HTML responses.
        as_json=request.accept_mimetypes.best=="application/json"
        def reject(message):
            if as_json:abort(make_response(jsonify(detail=message),422))
            abort(422,message)
        upload=request.files.get("file")
        if not upload:reject("CSV file is required")
        try:text=upload.read().decode("utf-8-sig");rows=list(csv.DictReader(io.StringIO(text)))
        except (UnicodeDecodeError,csv.Error):reject("Invalid CSV file")
        if not rows or len(rows)>5000:reject("CSV must contain 1 to 5000 rows")
        errors=[];validated=[];branches={b.name.lower():b for b in allowed_branches()}
        for number,row in enumerate(rows,2):
            try:
                name=str(row.get("Product Name","")).strip()[:250]
                if not name:raise ValueError("Product Name is required")
                branch=branches.get(str(row.get("Branch","")).strip().lower())
                if not branch:raise ValueError("Unknown or unauthorized Branch")
                validated.append({"name":name,"category":category_name(row.get("Category")),"barcode":barcode_available(row.get("Barcode")),
                    "purchase":_decimal(row.get("Purchase Price"),"purchase price"),"selling":_decimal(row.get("Selling Price"),"selling price"),
                    "opening":_quantity(row.get("Opening Stock"),"opening stock"),"low":_quantity(row.get("Low Stock Level"),"low stock level"),
                    "branch_id":branch.id,"branch":branch.name,"active":str(row.get("Active","true")).strip().lower() not in {"0","false","no"}})
            except ValueError as exc:errors.append({"row":number,"error":str(exc)})
        duplicate_codes=[x["barcode"] for x in validated if x["barcode"]]
        if len(duplicate_codes)!=len(set(duplicate_codes)):errors.append({"row":"file","error":"Duplicate barcode appears within the import"})
        if as_json and (errors or request.form.get("confirm")!="1"):
            preview=[] if errors else [{"name":x["name"],"category":x["category"],"barcode":x["barcode"],"purchase":str(x["purchase"]),
                "selling":str(x["selling"]),"opening":str(x["opening"]),"branch":x["branch"],"active":x["active"]} for x in validated[:50]]
            return jsonify(count=len(rows),errors=errors,rows=preview),422 if errors else 200
        if errors:return render_template("inventory_import.html",preview={"errors":errors,"count":len(rows)}),422
        if request.form.get("confirm")!="1":return render_template("inventory_import.html",preview={"errors":[],"count":len(validated),"payload":json.dumps(rows)})
        # Confirmation re-uploads/revalidates the CSV so no browser-supplied calculated values are trusted.
        now=now_utc()
        try:
            for item in validated:
                gid=str(uuid.uuid4());attrs={"barcode":item["barcode"],"category":item["category"],"purchase_price":str(item["purchase"]),"selling_price":str(item["selling"]),"low_stock_level":str(item["low"]),"source":"CLOUD_IMPORT"}
                p=MasterProjection(company_id=g.web_user.company_id,branch_id=item["branch_id"],entity_type="PRODUCT",global_id=gid,name=item["name"],attributes=attrs,is_active=item["active"],updated_at_utc=now);db().add(p);db().flush();set_barcode(p,item["barcode"])
                if item["opening"]:db().add(StockMovement(company_id=g.web_user.company_id,branch_id=item["branch_id"],event_id=str(uuid.uuid4()),product_global_id=gid,movement_type="OPENING_STOCK",quantity_delta=item["opening"],occurred_at_utc=now,metadata_json={"source":"CLOUD_IMPORT","user_id":g.web_user.id,"unit_cost":str(item["purchase"])}))
                audit("PRODUCT_IMPORTED",p,item["branch_id"],{"opening_stock":str(item["opening"])})
            db().commit()
        except IntegrityError:db().rollback();reject("Import conflicts with existing product data")
        if as_json:return jsonify(imported=len(validated))
        flash(f"Imported {len(validated)} products.","success");return redirect(url_for("products_page"))

    @app.get("/products/barcode-labels")
    @login_required
    def barcode_labels():
        ids=[]
        for raw in request.args.getlist("product_id"):
            try:ids.append(int(raw))
            except ValueError:pass
        quantity=max(1,min(request.args.get("quantity",1,type=int),100))
        products=db().scalars(select(MasterProjection).where(MasterProjection.id.in_(ids),MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.is_active.is_(True)).order_by(MasterProjection.name,MasterProjection.id)).all()
        # Products without a barcode still get a name and price label.
        labels=[p for p in products for _ in range(quantity)]
        missing=sum(1 for p in products if not str((p.attributes or {}).get("barcode") or "").strip())
        return render_template("inventory_labels.html",labels=labels,product_count=len(products),missing_barcodes=missing)

    @app.get("/products/<int:row_id>/barcode.svg")
    @login_required
    def product_barcode_svg(row_id):
        product=product_by_id(row_id);code=str((product.attributes or {}).get("barcode","")).strip()
        if not code:abort(404)
        import barcode as pybarcode
        from barcode.writer import SVGWriter
        stream=io.BytesIO();pybarcode.get("code128",code,writer=SVGWriter()).write(stream,
            {"write_text":False,"module_height":9,"quiet_zone":1})
        return Response(stream.getvalue(),mimetype="image/svg+xml",headers={"Cache-Control":"private, max-age=3600"})
