"""Tenant-safe CSV/XLSX onboarding import center."""
import csv,hashlib,io,uuid
from datetime import datetime
from decimal import Decimal,InvalidOperation
from flask import Response,abort,g,jsonify,make_response,redirect,render_template,request,url_for
from openpyxl import Workbook,load_workbook
from sqlalchemy import func,or_,select
from sqlalchemy.exc import IntegrityError
from .models import (Branch,CustomerLedgerEntry,FinancialProjection,InventoryCategory,
 MasterProjection,MigrationImport,MigrationImportError,ProductBarcode,
 RestaurantItemTypeConfigProjection,RestaurantProductItemTypeRelationProjection,RestaurantUomConfigProjection,
 RestaurantUomConversionProjection,RestaurantWarehouseConfigProjection,
 StockMovement,VendorLedgerEntry,now_utc)
from .restaurant_operations import OnlineRecipeVersion,create_recipe_version

MAX_FILE_BYTES=10*1024*1024
SCHEMAS={"categories":["name"],"item_types":["name","description","branch_code"],"uoms":["name","code","dimension","branch_code"],"uom_conversions":["from_uom_code","to_uom_code","factor","product_barcode","branch_code"],"warehouses":["name","code","is_default","branch_code"],"products":["name","barcode","category","item_type","base_uom_code","purchase_price","selling_price","low_stock_level","opening_stock","branch_code"],"recipes":["recipe_name","finished_product_barcode","yield_quantity","yield_uom_code","mode","ingredient_barcode","ingredient_quantity","ingredient_uom_code","branch_code"],"barcodes":["product_name","barcode"],"opening_stock":["product_name","barcode","quantity","warehouse_code","branch_code"],"customers":["name","mobile","customer_code","city","credit_limit","opening_udhar"],"customer_balances":["customer_name","mobile","customer_code","amount","branch_code"],"vendors":["name","phone","vendor_code","city","opening_payable"],"vendor_balances":["vendor_name","phone","vendor_code","amount","branch_code"],"expenses":["reference","date","category","description","amount","payment_method","branch_code"],"branches":["name","code","phone","address","city"]}
REQUIRED={"categories":{"name"},"item_types":{"name"},"uoms":{"name","code","dimension"},"uom_conversions":{"from_uom_code","to_uom_code","factor"},"warehouses":{"name","code"},"products":{"name"},"recipes":{"recipe_name","finished_product_barcode","yield_quantity","yield_uom_code","mode","ingredient_barcode","ingredient_quantity","ingredient_uom_code"},"barcodes":{"product_name","barcode"},"opening_stock":{"quantity"},"customers":{"name","mobile"},"customer_balances":{"amount"},"vendors":{"name","phone"},"vendor_balances":{"amount"},"expenses":{"reference","amount"},"branches":{"name","code"}}
def _norm(v):return "_".join(str(v or "").strip().lower().replace("/"," ").split())
def _read(upload):
 data=upload.read();name=(upload.filename or "").lower()
 if len(data)>MAX_FILE_BYTES:raise ValueError("Import files may not exceed 10 MB")
 if name.endswith(".csv"):rows=list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
 elif name.endswith(".xlsx"):
  ws=load_workbook(io.BytesIO(data),read_only=True,data_only=False,keep_links=False).active;values=ws.iter_rows(values_only=True);headers=[str(x or "").strip() for x in next(values,[])];rows=[{headers[i]:str(v) if v is not None else "" for i,v in enumerate(row) if i<len(headers)} for row in values]
 else:raise ValueError("Only CSV and XLSX files are supported")
 if not rows:raise ValueError("The import file contains no data rows")
 if len(rows)>25000:raise ValueError("One import may contain at most 25,000 rows")
 if any(str(value).lstrip().startswith("=") for row in rows for value in row.values()):raise ValueError("Spreadsheet formulas are not permitted; upload values only")
 return data,rows
def _money(v):
 try:v=Decimal(str(v or 0))
 except (InvalidOperation,ValueError,TypeError):raise ValueError("Invalid numeric value")
 if not v.is_finite() or v<0:raise ValueError("Value must be zero or greater")
 return v
def _values(job,row):return {target:str(row.get(source,"") if row.get(source,"") is not None else "").strip() for target,source in (job.mapping or {}).items() if source}
def _row_key(kind,v):
 fields={"categories":("name",),"item_types":("name",),"uoms":("code",),"uom_conversions":("from_uom_code","to_uom_code","product_barcode"),"warehouses":("branch_code","code"),"products":("barcode",),"recipes":("branch_code","recipe_name","ingredient_barcode"),"barcodes":("barcode",),"opening_stock":("branch_code","warehouse_code","barcode"),"customers":("mobile",),"customer_balances":("branch_code","mobile","customer_code"),"vendors":("phone",),"vendor_balances":("branch_code","phone","vendor_code"),"expenses":("branch_code","reference"),"branches":("code",)}[kind]
 values=tuple(str(v.get(field,"")).strip().casefold() for field in fields)
 return values if any(values) else None
def _bool(v):
 value=str(v or "").strip().lower()
 if value in {"1","true","yes","y"}:return True
 if value in {"","0","false","no","n"}:return False
 raise ValueError("Boolean value must be yes/no or true/false")
def _csv_safe(value):
 text=str(value or "")
 return "'"+text if text.lstrip().startswith(("=","+","-","@")) else text
def _find(session,company,kind,name="",contact=""):
 for row in session.scalars(select(MasterProjection).where(MasterProjection.company_id==company,MasterProjection.entity_type==kind)):
  a=row.attributes or {};number=a.get("mobile") or a.get("phone") or a.get("barcode") or ""
  if (name and row.name.casefold()==name.casefold()) or (contact and str(number).casefold()==contact.casefold()):return row
def _branch(session,company,allowed,code,fallback):
 row=session.scalar(select(Branch).where(Branch.company_id==company,func.lower(Branch.code)==code.lower())) if code else session.get(Branch,fallback)
 if not row or row.id not in allowed:raise ValueError("Valid permitted branch is required")
 return row.id
def _opening(session,job,n,entity,gid,bid,amount,user,warehouse_global_id=None):
 ref=f"MIG-{job.public_id}-{n}"
 if entity=="PRODUCT":session.add(StockMovement(company_id=job.company_id,branch_id=bid,warehouse_global_id=warehouse_global_id,event_id=str(uuid.uuid5(uuid.UUID(job.public_id),str(n))),product_global_id=gid,movement_type="OPENING_STOCK",quantity_delta=amount,occurred_at_utc=now_utc(),metadata_json={"source":"MIGRATION","import_id":job.public_id,"row":n}))
 elif entity=="CUSTOMER":session.add(CustomerLedgerEntry(company_id=job.company_id,branch_id=bid,customer_global_id=gid,entry_type="OPENING_BALANCE",reference=ref,description="Imported opening Udhar",debit=amount,credit=0,payment_method="",notes="",occurred_at_utc=now_utc(),created_at_utc=now_utc(),created_by_user_id=user))
 else:session.add(VendorLedgerEntry(company_id=job.company_id,branch_id=bid,vendor_global_id=gid,entry_type="OPENING_BALANCE",reference=ref,description="Imported opening payable",debit=0,credit=amount,payment_method="",notes="",occurred_at_utc=now_utc(),created_at_utc=now_utc(),created_by_user_id=user))

def register_migration_routes(app,db,login_required,branch_ids,page_result):
 def admin():
  if g.web_user.role not in {"OWNER","ADMIN"}:abort(403)
 def owned(pid,lock=False):
  q=select(MigrationImport).where(MigrationImport.public_id==pid,MigrationImport.company_id==g.web_user.company_id);job=db().scalar(q.with_for_update() if lock else q)
  if not job:abort(404)
  if job.branch_id and job.branch_id not in branch_ids(g.web_user):abort(403)
  return job
 @app.route("/settings/import",methods=["GET","POST"],endpoint="migration_center")
 @login_required
 def center():
  admin()
  if request.method=="POST":
   as_json=request.accept_mimetypes.best=="application/json"
   def reject(message):
    if as_json:abort(make_response(jsonify(error=message),422))
    abort(422,message)
   def done(job):
    target=url_for("migration_preview",public_id=job.public_id)
    return jsonify(url=target) if as_json else redirect(target)
   kind=request.form.get("import_type","");upload=request.files.get("file");branch=request.form.get("branch_id",type=int)
   if kind not in SCHEMAS or not upload:reject("Import type and file are required")
   if branch and branch not in branch_ids(g.web_user):abort(403)
   try:data,rows=_read(upload)
   except ValueError as e:reject(str(e))
   digest=hashlib.sha256(data).hexdigest();scope="branch:"+str(branch) if branch else "company";existing=db().scalar(select(MigrationImport).where(MigrationImport.company_id==g.web_user.company_id,MigrationImport.scope_key==scope,MigrationImport.import_type==kind,MigrationImport.content_hash==digest))
   if existing:return done(existing)
   headers=list(rows[0]);mapping={f:next((h for h in headers if _norm(h)==_norm(f)),"") for f in SCHEMAS[kind]};job=MigrationImport(public_id=str(uuid.uuid4()),company_id=g.web_user.company_id,branch_id=branch,scope_key=scope,import_type=kind,source_name=(upload.filename or "import")[:255],content_hash=digest,mapping=mapping,source_rows=rows,status="PREVIEW",total_count=len(rows),valid_count=0,warning_count=0,error_count=0,applied_count=0,created_by_user_id=g.web_user.id,created_at_utc=now_utc());db().add(job)
   try:db().commit()
   except IntegrityError:db().rollback();job=db().scalar(select(MigrationImport).where(MigrationImport.company_id==g.web_user.company_id,MigrationImport.scope_key==scope,MigrationImport.import_type==kind,MigrationImport.content_hash==digest))
   return done(job)
  jobs=db().scalars(select(MigrationImport).where(MigrationImport.company_id==g.web_user.company_id).order_by(MigrationImport.created_at_utc.desc()).limit(100)).all();branches=db().scalars(select(Branch).where(Branch.company_id==g.web_user.company_id,Branch.id.in_(branch_ids(g.web_user))).order_by(Branch.name)).all();return render_template("migration_center.html",schemas=SCHEMAS,jobs=jobs,branches=branches)
 @app.route("/settings/import/<public_id>",methods=["GET","POST"],endpoint="migration_preview")
 @login_required
 def preview(public_id):
  admin();job=owned(public_id,request.method=="POST");headers=list((job.source_rows or [{}])[0])
  if request.method=="POST":
   job.mapping={f:request.form.get("map_"+f,"") for f in SCHEMAS[job.import_type]};db().query(MigrationImportError).filter_by(import_id=job.id).delete();valid=errors=warnings=0;seen={}
   recipe_definitions={}
   for n,row in enumerate(job.source_rows,2):
    v=_values(job,row)
    try:
     missing=[x for x in REQUIRED[job.import_type] if not v.get(x)]
     if missing:raise ValueError("Missing required field(s): "+", ".join(sorted(missing)))
     for key in ("amount","quantity","opening_stock","opening_udhar","opening_payable","purchase_price","selling_price","credit_limit","low_stock_level","yield_quantity","ingredient_quantity"):
      if v.get(key):_money(v[key])
     if job.import_type=="uom_conversions":
      if _money(v.get("factor"))<=0:raise ValueError("Conversion factor must be greater than zero")
      if v.get("from_uom_code","").casefold()==v.get("to_uom_code","").casefold():raise ValueError("From and to UOM must differ")
     if job.import_type=="uoms" and v.get("dimension","").upper() not in {"COUNT","WEIGHT","VOLUME","LENGTH"}:raise ValueError("UOM dimension must be COUNT, WEIGHT, VOLUME, or LENGTH")
     if job.import_type=="warehouses":_bool(v.get("is_default"))
     if job.import_type=="recipes":
      if _money(v.get("yield_quantity"))<=0 or _money(v.get("ingredient_quantity"))<=0:raise ValueError("Recipe quantities must be greater than zero")
      if v.get("mode","").upper() not in {"BATCH","MADE_TO_ORDER"}:raise ValueError("Recipe mode must be BATCH or MADE_TO_ORDER")
      allowed=branch_ids(g.web_user);bid=_branch(db(),job.company_id,allowed,v.get("branch_code",""),job.branch_id or (allowed[0] if len(allowed)==1 else None))
      def product_for_preview(barcode):
       barcode_row=db().scalar(select(ProductBarcode).where(ProductBarcode.company_id==job.company_id,func.lower(ProductBarcode.barcode)==barcode.lower(),ProductBarcode.is_active.is_(True)))
       product=db().scalar(select(MasterProjection).where(MasterProjection.company_id==job.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.global_id==barcode_row.product_global_id,MasterProjection.is_active.is_(True))) if barcode_row else None
       if not product:
        for candidate in db().scalars(select(MasterProjection).where(MasterProjection.company_id==job.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.is_active.is_(True))):
         if str((candidate.attributes or {}).get("barcode") or "").casefold()==barcode.casefold():product=candidate;break
       if not product:raise ValueError("Product barcode was not found: "+barcode)
       return product
      def uom_for_preview(code):
       uom=db().scalar(select(RestaurantUomConfigProjection).where(RestaurantUomConfigProjection.company_id==job.company_id,RestaurantUomConfigProjection.branch_id==bid,func.lower(RestaurantUomConfigProjection.code)==code.lower(),RestaurantUomConfigProjection.is_active.is_(True)))
       if not uom:raise ValueError("UOM code was not found in the selected branch: "+code)
       return uom
      finished=product_for_preview(v["finished_product_barcode"]);ingredient=product_for_preview(v["ingredient_barcode"]);uom_for_preview(v["yield_uom_code"]);ingredient_uom=uom_for_preview(v["ingredient_uom_code"])
      base_uom=(ingredient.attributes or {}).get("base_uom_global_id")
      if base_uom and base_uom!=ingredient_uom.uom_global_id:
       conversion=db().scalar(select(RestaurantUomConversionProjection).where(RestaurantUomConversionProjection.company_id==job.company_id,RestaurantUomConversionProjection.branch_id==bid,RestaurantUomConversionProjection.from_uom_global_id==ingredient_uom.uom_global_id,RestaurantUomConversionProjection.to_uom_global_id==base_uom,or_(RestaurantUomConversionProjection.product_global_id==ingredient.global_id,RestaurantUomConversionProjection.product_global_id.is_(None)),RestaurantUomConversionProjection.is_active.is_(True)))
       if not conversion:raise ValueError("No active UOM conversion exists for "+ingredient.name)
      definition=(v["finished_product_barcode"].casefold(),v["yield_quantity"],v["yield_uom_code"].casefold(),v["mode"].upper())
      recipe_key=(bid,v["recipe_name"].casefold())
      if recipe_key in recipe_definitions and recipe_definitions[recipe_key]!=definition:raise ValueError("Recipe definition differs between rows for "+v["recipe_name"])
      recipe_definitions[recipe_key]=definition
     if job.import_type=="expenses" and v.get("date"):
      try:datetime.fromisoformat(v["date"])
      except ValueError:raise ValueError("Date must be ISO format YYYY-MM-DD")
     key=_row_key(job.import_type,v)
     if key and key in seen:raise ValueError(f"Duplicate row; same import identity as row {seen[key]}")
     if key:seen[key]=n
     valid+=1
    except ValueError as e:errors+=1;db().add(MigrationImportError(import_id=job.id,row_number=n,severity="ERROR",message=str(e),source_row=row))
   job.valid_count=valid;job.warning_count=warnings;job.error_count=errors;job.status="VALIDATED" if not errors else "INVALID";db().commit()
  issues=db().scalars(select(MigrationImportError).where(MigrationImportError.import_id==job.id).order_by(MigrationImportError.row_number).limit(250)).all();return render_template("migration_preview.html",job=job,headers=headers,fields=SCHEMAS[job.import_type],issues=issues,rows=(job.source_rows or [])[:20])
 @app.post("/settings/import/<public_id>/apply",endpoint="migration_apply")
 @login_required
 def apply(public_id):
  admin();job=owned(public_id,True)
  if job.status=="APPLIED":return redirect(url_for("migration_preview",public_id=public_id))
  if job.status!="VALIDATED" or job.error_count:abort(422,"Validate successfully before applying")
  if request.form.get("confirm_apply")!="yes":abort(422,"Explicit import confirmation is required")
  allowed=branch_ids(g.web_user);applied=warnings=0;lookup={}
  for entity in ("PRODUCT","CUSTOMER","VENDOR"):
   by_name={};by_contact={}
   for master in db().scalars(select(MasterProjection).where(MasterProjection.company_id==job.company_id,MasterProjection.entity_type==entity)):
    attrs=master.attributes or {};contact=str(attrs.get("mobile") or attrs.get("phone") or attrs.get("barcode") or "").casefold();by_name[master.name.casefold()]=master
    if contact:by_contact[contact]=master
   lookup[entity]=(by_name,by_contact)
  try:
   if job.import_type=="recipes":
    grouped={}
    for n,source in enumerate(job.source_rows,2):
     v=_values(job,source);bid=_branch(db(),job.company_id,allowed,v.get("branch_code",""),job.branch_id or (allowed[0] if len(allowed)==1 else None))
     key=(bid,v["recipe_name"].casefold());group=grouped.setdefault(key,{"branch_id":bid,"name":v["recipe_name"],"finished":v["finished_product_barcode"],"yield_quantity":v["yield_quantity"],"yield_uom":v["yield_uom_code"],"mode":v["mode"].upper(),"ingredients":[],"row":n})
     if (group["finished"].casefold()!=v["finished_product_barcode"].casefold() or group["yield_quantity"]!=v["yield_quantity"] or group["yield_uom"].casefold()!=v["yield_uom_code"].casefold() or group["mode"]!=v["mode"].upper()):raise ValueError(f"Recipe definition differs between rows for {v['recipe_name']}")
     group["ingredients"].append(v)
    for (bid,name_key),group in grouped.items():
     def product_for(barcode):
      barcode_row=db().scalar(select(ProductBarcode).where(ProductBarcode.company_id==job.company_id,func.lower(ProductBarcode.barcode)==barcode.lower(),ProductBarcode.is_active.is_(True)))
      row=db().scalar(select(MasterProjection).where(MasterProjection.company_id==job.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.global_id==barcode_row.product_global_id,MasterProjection.is_active.is_(True))) if barcode_row else lookup["PRODUCT"][1].get(barcode.casefold())
      if not row:raise ValueError("Product barcode was not found: "+barcode)
      return row
     def uom_for(code):
      row=db().scalar(select(RestaurantUomConfigProjection).where(RestaurantUomConfigProjection.company_id==job.company_id,RestaurantUomConfigProjection.branch_id==bid,func.lower(RestaurantUomConfigProjection.code)==code.lower(),RestaurantUomConfigProjection.is_active.is_(True)))
      if not row:raise ValueError("UOM code was not found in the selected branch: "+code)
      return row
     finished=product_for(group["finished"]);yield_uom=uom_for(group["yield_uom"])
     current=db().scalar(select(OnlineRecipeVersion).where(OnlineRecipeVersion.company_id==job.company_id,OnlineRecipeVersion.branch_id==bid,func.lower(OnlineRecipeVersion.name)==name_key,OnlineRecipeVersion.is_current.is_(True)))
     recipe_gid=current.recipe_global_id if current else str(uuid.uuid4())
     ingredients=[]
     for item in group["ingredients"]:
      ingredient=product_for(item["ingredient_barcode"]);ingredient_uom=uom_for(item["ingredient_uom_code"])
      ingredients.append({"product_global_id":ingredient.global_id,"quantity":item["ingredient_quantity"],"uom_global_id":ingredient_uom.uom_global_id})
     command=str(uuid.uuid5(uuid.UUID(job.public_id),f"recipe:{bid}:{name_key}"))
     create_recipe_version(db(),job.company_id,g.web_user.id,bid,{"recipe_global_id":recipe_gid,"name":group["name"],"finished_product_global_id":finished.global_id,"yield_quantity":group["yield_quantity"],"yield_uom_global_id":yield_uom.uom_global_id,"mode":group["mode"],"ingredients":ingredients},command)
     applied+=len(group["ingredients"])
    job.applied_count=applied;job.warning_count=warnings;job.status="APPLIED";job.applied_at_utc=now_utc();db().commit()
    return redirect(url_for("migration_preview",public_id=public_id))
   for n,source in enumerate(job.source_rows,2):
    v=_values(job,source);kind=job.import_type;bid=_branch(db(),job.company_id,allowed,v.get("branch_code",""),job.branch_id or (allowed[0] if len(allowed)==1 else None)) if kind not in {"categories","branches"} else None
    if kind=="categories":
     if db().scalar(select(InventoryCategory.id).where(InventoryCategory.company_id==job.company_id,func.lower(InventoryCategory.name)==v["name"].lower())):warnings+=1;continue
     db().add(InventoryCategory(company_id=job.company_id,name=v["name"][:120],is_active=True,created_at_utc=now_utc(),updated_at_utc=now_utc()))
    elif kind=="branches":
     if db().scalar(select(Branch.id).where(Branch.company_id==job.company_id,func.lower(Branch.code)==v["code"].lower())):warnings+=1;continue
     db().add(Branch(company_id=job.company_id,global_id=str(uuid.uuid4()),name=v["name"][:200],code=v["code"][:40].upper(),phone=v.get("phone","")[:50],address=v.get("address","")[:1000],city=v.get("city","")[:100],is_active=True))
    elif kind=="item_types":
     if db().scalar(select(RestaurantItemTypeConfigProjection.id).where(RestaurantItemTypeConfigProjection.company_id==job.company_id,RestaurantItemTypeConfigProjection.branch_id==bid,func.lower(RestaurantItemTypeConfigProjection.name)==v["name"].lower())):warnings+=1;continue
     gid=str(uuid.uuid4());db().add(RestaurantItemTypeConfigProjection(company_id=job.company_id,branch_id=bid,item_type_global_id=gid,name=v["name"][:250],description=v.get("description","")[:1000],is_active=True,revision_updated_at_utc=now_utc(),revision_event_id=str(uuid.uuid4()),created_at_utc=now_utc(),updated_at_utc=now_utc()))
    elif kind=="uoms":
     if db().scalar(select(RestaurantUomConfigProjection.id).where(RestaurantUomConfigProjection.company_id==job.company_id,RestaurantUomConfigProjection.branch_id==bid,func.lower(RestaurantUomConfigProjection.code)==v["code"].lower())):warnings+=1;continue
     gid=str(uuid.uuid4());db().add(RestaurantUomConfigProjection(company_id=job.company_id,branch_id=bid,uom_global_id=gid,name=v["name"][:120],code=v["code"][:80].upper(),dimension=v["dimension"][:20].upper(),is_active=True,revision_updated_at_utc=now_utc(),revision_event_id=str(uuid.uuid4()),created_at_utc=now_utc(),updated_at_utc=now_utc()))
    elif kind=="warehouses":
     if db().scalar(select(RestaurantWarehouseConfigProjection.id).where(RestaurantWarehouseConfigProjection.company_id==job.company_id,RestaurantWarehouseConfigProjection.branch_id==bid,func.lower(RestaurantWarehouseConfigProjection.code)==v["code"].lower())):warnings+=1;continue
     is_default=_bool(v.get("is_default"));
     if is_default and db().scalar(select(RestaurantWarehouseConfigProjection.id).where(RestaurantWarehouseConfigProjection.company_id==job.company_id,RestaurantWarehouseConfigProjection.branch_id==bid,RestaurantWarehouseConfigProjection.is_default.is_(True))):raise ValueError("Branch already has a default warehouse")
     gid=str(uuid.uuid4());db().add(RestaurantWarehouseConfigProjection(company_id=job.company_id,branch_id=bid,warehouse_global_id=gid,name=v["name"][:200],code=v["code"][:20].upper(),is_active=True,is_default=is_default,revision_updated_at_utc=now_utc(),revision_event_id=str(uuid.uuid4()),created_at_utc=now_utc(),updated_at_utc=now_utc()))
    elif kind=="uom_conversions":
     def uom(code):return db().scalar(select(RestaurantUomConfigProjection).where(RestaurantUomConfigProjection.company_id==job.company_id,RestaurantUomConfigProjection.branch_id==bid,func.lower(RestaurantUomConfigProjection.code)==code.lower(),RestaurantUomConfigProjection.is_active.is_(True)))
     source_uom,target_uom=uom(v["from_uom_code"]),uom(v["to_uom_code"])
     if not source_uom or not target_uom:raise ValueError("Both UOM codes must exist in the selected branch")
     if source_uom.dimension!=target_uom.dimension:raise ValueError("UOM conversion dimensions are incompatible")
     product_gid=None
     if v.get("product_barcode"):
      product=lookup["PRODUCT"][1].get(v["product_barcode"].casefold())
      if not product:raise ValueError("Product barcode was not found")
      product_gid=product.global_id
     duplicate=db().scalar(select(RestaurantUomConversionProjection.id).where(RestaurantUomConversionProjection.company_id==job.company_id,RestaurantUomConversionProjection.branch_id==bid,RestaurantUomConversionProjection.from_uom_global_id==source_uom.uom_global_id,RestaurantUomConversionProjection.to_uom_global_id==target_uom.uom_global_id,RestaurantUomConversionProjection.product_global_id==product_gid))
     if duplicate:warnings+=1;continue
     db().add(RestaurantUomConversionProjection(company_id=job.company_id,branch_id=bid,conversion_global_id=str(uuid.uuid4()),from_uom_global_id=source_uom.uom_global_id,to_uom_global_id=target_uom.uom_global_id,factor=str(_money(v["factor"])),product_global_id=product_gid,is_active=True,revision_updated_at_utc=now_utc(),revision_event_id=str(uuid.uuid4()),created_at_utc=now_utc(),updated_at_utc=now_utc()))
    elif kind in {"products","customers","vendors"}:
     entity={"products":"PRODUCT","customers":"CUSTOMER","vendors":"VENDOR"}[kind];contact=v.get("barcode") or v.get("mobile") or v.get("phone")
     by_name,by_contact=lookup[entity]
     if contact and contact.casefold() in by_contact:warnings+=1;continue
     if v["name"].casefold() in by_name:raise ValueError(entity.title()+" name already exists with a different identifier; resolve explicitly")
     gid=str(uuid.uuid4());attrs={**v,"source":"MIGRATION:"+job.public_id};row=MasterProjection(company_id=job.company_id,branch_id=bid,entity_type=entity,global_id=gid,name=v["name"][:250],attributes=attrs,is_active=True,updated_at_utc=now_utc());db().add(row);by_name[row.name.casefold()]=row
     if contact:by_contact[contact.casefold()]=row
     if entity=="PRODUCT" and v.get("barcode"):db().add(ProductBarcode(company_id=job.company_id,product_global_id=gid,barcode=v["barcode"][:120],is_active=True,updated_at_utc=now_utc()))
     if entity=="PRODUCT" and v.get("base_uom_code"):
      base=db().scalar(select(RestaurantUomConfigProjection).where(RestaurantUomConfigProjection.company_id==job.company_id,RestaurantUomConfigProjection.branch_id==bid,func.lower(RestaurantUomConfigProjection.code)==v["base_uom_code"].lower(),RestaurantUomConfigProjection.is_active.is_(True)))
      if not base:raise ValueError("Base UOM code was not found in the selected branch")
      row.attributes={**row.attributes,"base_uom_global_id":base.uom_global_id}
     if entity=="PRODUCT" and v.get("item_type"):
      item_type=db().scalar(select(RestaurantItemTypeConfigProjection).where(RestaurantItemTypeConfigProjection.company_id==job.company_id,RestaurantItemTypeConfigProjection.branch_id==bid,func.lower(RestaurantItemTypeConfigProjection.name)==v["item_type"].lower(),RestaurantItemTypeConfigProjection.is_active.is_(True)))
      if not item_type:raise ValueError("Item type was not found in the selected branch")
      stamp=now_utc();db().add(RestaurantProductItemTypeRelationProjection(company_id=job.company_id,branch_id=bid,product_global_id=gid,item_type_global_id=item_type.item_type_global_id,revision_updated_at_utc=stamp,revision_event_id=str(uuid.uuid4()),created_at_utc=stamp,updated_at_utc=stamp))
     amount=_money(v.get({"PRODUCT":"opening_stock","CUSTOMER":"opening_udhar","VENDOR":"opening_payable"}[entity],0))
     if amount:_opening(db(),job,n,entity,gid,bid,amount,g.web_user.id)
    elif kind=="barcodes":
     row=lookup["PRODUCT"][0].get(v["product_name"].casefold())
     if not row:raise ValueError("Product not found")
     if db().scalar(select(ProductBarcode.id).where(ProductBarcode.company_id==job.company_id,ProductBarcode.barcode==v["barcode"])):warnings+=1;continue
     db().add(ProductBarcode(company_id=job.company_id,product_global_id=row.global_id,barcode=v["barcode"][:120],is_active=True,updated_at_utc=now_utc()))
    elif kind in {"opening_stock","customer_balances","vendor_balances"}:
     entity={"opening_stock":"PRODUCT","customer_balances":"CUSTOMER","vendor_balances":"VENDOR"}[kind];name=(v.get("product_name") or v.get("customer_name") or v.get("vendor_name") or "").casefold();contact=(v.get("barcode") or v.get("mobile") or v.get("phone") or v.get("customer_code") or v.get("vendor_code") or "").casefold();row=lookup[entity][1].get(contact) if contact else None
     if not row and name:raise ValueError(entity.title()+" matching requires barcode, mobile, phone, or explicit code; name-only matching is unsafe")
     if not row:raise ValueError(entity.title()+" not found")
     warehouse_gid=None
     if kind=="opening_stock" and v.get("warehouse_code"):
      warehouse=db().scalar(select(RestaurantWarehouseConfigProjection).where(RestaurantWarehouseConfigProjection.company_id==job.company_id,RestaurantWarehouseConfigProjection.branch_id==bid,func.lower(RestaurantWarehouseConfigProjection.code)==v["warehouse_code"].lower(),RestaurantWarehouseConfigProjection.is_active.is_(True)))
      if not warehouse:raise ValueError("Warehouse code was not found in the selected branch")
      warehouse_gid=warehouse.warehouse_global_id
     _opening(db(),job,n,entity,row.global_id,bid,_money(v.get("quantity") or v.get("amount")),g.web_user.id,warehouse_gid)
    else:
     if db().scalar(select(FinancialProjection.id).where(FinancialProjection.company_id==job.company_id,FinancialProjection.entity_type=="EXPENSE",FinancialProjection.document_number==v["reference"])):warnings+=1;continue
     db().add(FinancialProjection(company_id=job.company_id,branch_id=bid,entity_type="EXPENSE",global_id=str(uuid.uuid4()),status="POSTED",document_number=v["reference"][:100],amount=_money(v["amount"]),projection={**v,"source":"MIGRATION:"+job.public_id},updated_at_utc=now_utc()))
    applied+=1
   job.applied_count=applied;job.warning_count=warnings;job.status="APPLIED";job.applied_at_utc=now_utc();db().commit()
  except Exception as e:db().rollback();abort(422,"Import was not applied: "+str(e))
  return redirect(url_for("migration_preview",public_id=public_id))
 @app.get("/settings/import/templates/<kind>.<fmt>",endpoint="migration_template")
 @login_required
 def template(kind,fmt):
  admin()
  if kind not in SCHEMAS or fmt not in {"csv","xlsx"}:abort(404)
  if fmt=="csv":out=io.StringIO();csv.writer(out).writerow(SCHEMAS[kind]);data=out.getvalue();mime="text/csv"
  else:out=io.BytesIO();book=Workbook();book.active.append(SCHEMAS[kind]);book.save(out);data=out.getvalue();mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
  return Response(data,mimetype=mime,headers={"Content-Disposition":f'attachment; filename="kaanix-{kind}.{fmt}"'})
 @app.get("/settings/import/<public_id>/errors.csv",endpoint="migration_errors")
 @login_required
 def errors(public_id):
  admin();job=owned(public_id);out=io.StringIO();w=csv.writer(out);w.writerow(["row","severity","message","source"])
  for e in db().scalars(select(MigrationImportError).where(MigrationImportError.import_id==job.id).order_by(MigrationImportError.row_number)):w.writerow([e.row_number,e.severity,_csv_safe(e.message),_csv_safe(str(e.source_row))])
  return Response(out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":f'attachment; filename="{job.public_id}-errors.csv"'})
