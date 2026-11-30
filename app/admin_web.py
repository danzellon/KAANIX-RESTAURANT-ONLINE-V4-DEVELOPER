"""Phase 6 tenant administration, settings, branches, terminals and audit."""
import json,math,os
from pathlib import Path
from calendar import monthrange
from datetime import datetime,timedelta,timezone
from functools import wraps
from zoneinfo import ZoneInfo,available_timezones
from flask import abort,flash,g,redirect,render_template,request,url_for,send_file
from sqlalchemy import func,inspect,or_,select,text
from sqlalchemy.exc import IntegrityError
from .models import (Branch,CloudPaymentAllocation,CloudTerminal,CloudUser,Company,CompanySettings,FinancialProjection,
    MasterProjection,SecurityAudit,StockMovement,now_utc)
from .payment_methods import DEFAULT_METHODS,configured_methods
from .permissions import ENDPOINT_PERMISSIONS,has_permission

DEFAULTS={
 "business":{"legal_name":"","phone":"","whatsapp":"","email":"","address":"","city":"","country":"Pakistan","currency":"PKR","currency_symbol":"Rs","timezone":"Asia/Karachi","ntn":"","strn":"","footer":"","logo_ext":""},
 "pos":{"default_branch_id":"","default_customer_id":"","default_payment_method":"CASH","allow_cash":True,"allow_credit":True,"allow_online":True,"allow_cheque":True,"require_customer_credit":True,"require_cash_session":True,"auto_print":False,"negative_stock":False,"scanner_submit":True,"discount_presets":"5,10,15","tax_enabled":False,"tax_name":"GST","tax_rate":"0","tax_inclusive":False,"tax_order_types":"WALK_IN,DINE_IN,TAKEAWAY,PICKUP,DELIVERY","tax_branch_ids":"","tax_effective_from":"","tax_effective_to":""},
 "receipt":{"show_logo":True,"show_business_name":True,"show_branch":True,"show_phone":True,"show_address":True,"show_ntn":True,"show_strn":True,"show_cashier":True,"show_customer":True,"show_invoice":True,"show_datetime":True,"footer":"","thank_you":"Thank you for shopping with us.","paper_width":"80mm"},
 "inventory":{"default_low_stock_level":"5","label_width":"50","label_height":"30","show_cost_to_cashier":False},
 "credit":{"enabled":True,"require_customer":True,"default_limit":"0","warn_near_limit":True,"offline_credit":False},
 "purchase":{"default_branch_id":"","default_payment_method":"CASH","number_prefix":"PUR"}}
SECTIONS={"business":"Business","pos":"POS Settings","receipt":"Receipt / Invoice","inventory":"Inventory","credit":"Customers & Credit","purchase":"Purchases & Vendors"}

def register_admin_routes(app,db,branch_ids,login_required,page_result):
 def admin_required(view):
  @wraps(view)
  @login_required
  def wrapped(*args,**kwargs):
   required=ENDPOINT_PERMISSIONS.get(request.endpoint)
   if g.web_user.role not in {"OWNER","ADMIN"} and not (required and has_permission(g.web_user,required)):abort(403)
   return view(*args,**kwargs)
  return wrapped
 def settings():
  row=db().scalar(select(CompanySettings).where(CompanySettings.company_id==g.web_user.company_id))
  if not row:
   row=CompanySettings(company_id=g.web_user.company_id,business=dict(DEFAULTS["business"]),pos=dict(DEFAULTS["pos"]),receipt=dict(DEFAULTS["receipt"]),inventory=dict(DEFAULTS["inventory"]),credit=dict(DEFAULTS["credit"]),purchase=dict(DEFAULTS["purchase"]),updated_at_utc=now_utc(),updated_by_user_id=g.web_user.id);db().add(row);db().flush()
  return row
 def audit(action,module,entity_type="",reference="",details=None,branch_id=None,user=None):
  actor=user or g.web_user;db().add(SecurityAudit(company_id=actor.company_id,branch_id=branch_id,user_id=actor.id,username=actor.username,action=action,module=module,entity_type=entity_type,entity_reference=str(reference)[:120],details=details or {},created_at_utc=now_utc()))
 app.extensions["kaanix_admin_audit"]=audit;app.extensions["kaanix_company_settings"]=settings
 def logo_root():return Path(os.environ.get("KAANIX_UPLOAD_DIR",str(Path(app.instance_path)/"kaanix-uploads")))
 def logo_path(company,ext):return logo_root()/str(company)/("company-logo."+ext)

 @app.get("/settings")
 @login_required
 def settings_index():return render_template("settings_index.html")

 @app.route("/settings/payment-methods",methods=["GET","POST"],endpoint="payment_methods_admin")
 @admin_required
 def payment_methods_admin():
  row=settings();pos=dict(DEFAULTS["pos"]);pos.update(row.pos or {})
  current=configured_methods(pos)
  historical={str(x[0]).upper() for x in db().execute(select(CloudPaymentAllocation.method_code).where(CloudPaymentAllocation.company_id==g.web_user.company_id)).all()}
  for sale in db().scalars(select(FinancialProjection).where(FinancialProjection.company_id==g.web_user.company_id,FinancialProjection.entity_type=="SALE")).all():
   method=str((sale.projection or {}).get("payment_method") or "").upper()
   if method and method!="SPLIT": historical.add(method)
  if request.method=="POST":
   try: submitted=json.loads(request.form.get("methods_json",""))
   except (TypeError,ValueError):abort(422,"Payment methods could not be saved. Refresh and try again.")
   if not isinstance(submitted,list):abort(422,"Payment methods could not be saved. Refresh and try again.")
   methods=[];old={x["code"]:x for x in current}
   for index,item in enumerate(submitted):
    if not isinstance(item,dict):abort(422,"Invalid payment method")
    code=str(item.get("code") or "").strip().upper()[:30]
    if not code:continue
    if not code.replace("_","").isalnum() or any(x["code"]==code for x in methods):abort(422,"Each payment code must be unique")
    category=str(item.get("category") or "").strip().upper()[:20]
    if category not in {"CASH","CARD","DIGITAL","OTHER"}:abort(422,"Invalid payment category")
    if code in historical and code in old and category!=old[code]["category"]:abort(422,"A payment method used by historical sales cannot change category")
    methods.append({"code":code,"name":str(item.get("name") or "").strip()[:80] or code,"category":category,
      "reference_required":bool(item.get("reference_required")),"enabled":bool(item.get("enabled")),"sort_order":index+1})
   if not methods:abort(422,"At least one payment method is required")
   pos["payment_methods"]=methods;row.pos=pos;row.updated_at_utc=now_utc();row.updated_by_user_id=g.web_user.id
   audit("PAYMENT_METHODS_CHANGED","SETTINGS","COMPANY",g.web_user.company_id,{"count":len(methods)});db().commit();flash("Payment methods saved.","success");return redirect(url_for("payment_methods_admin"))
  return render_template("payment_methods.html",methods=[dict(x,referenced=x["code"] in historical) for x in current],defaults=DEFAULT_METHODS)

 @app.route("/settings/<section>",methods=["GET","POST"])
 @admin_required
 def settings_section(section):
  if section not in SECTIONS:abort(404)
  row=settings();current=dict(DEFAULTS[section]);current.update(getattr(row,section) or {})
  if request.method=="POST":
   old=dict(current);allowed=set(DEFAULTS[section]);updated={}
   for key,default in DEFAULTS[section].items():
    if isinstance(default,bool):updated[key]=request.form.get(key)=="1"
    else:updated[key]=request.form.get(key,str(default)).strip()[:1000]
   if section=="business":
    # logo_ext is managed exclusively by the validated upload endpoint.  It
    # is intentionally not a form field, so preserve it on ordinary saves.
    updated["logo_ext"]=str(old.get("logo_ext") or "")
    try:ZoneInfo(updated["timezone"])
    except Exception:abort(422,"Valid timezone required")
   if section=="pos":updated["negative_stock"]=False
   if section=="credit":updated["offline_credit"]=False
   setattr(row,section,updated);row.updated_at_utc=now_utc();row.updated_by_user_id=g.web_user.id;audit("SETTINGS_CHANGED","SETTINGS","COMPANY",g.web_user.company_id,{"section":section,"old":old,"new":updated});db().commit();flash(SECTIONS[section]+" saved.","success");return redirect(url_for("settings_section",section=section))
  branch_rows=db().scalars(select(Branch).where(Branch.company_id==g.web_user.company_id,Branch.is_active.is_(True)).order_by(Branch.name)).all();customers=db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER",MasterProjection.is_active.is_(True)).order_by(MasterProjection.name).limit(250)).all()
  return render_template("settings_section.html",section=section,title=SECTIONS[section],values=current,defaults=DEFAULTS[section],branches=branch_rows,customers=customers,timezones=sorted(available_timezones()) if section=="business" else [])

 @app.get("/company-logo",endpoint="company_logo")
 @login_required
 def company_logo():
  ext=(settings().business or {}).get("logo_ext","")
  if ext not in {"png","jpg","webp"}:abort(404)
  path=logo_path(g.web_user.company_id,ext)
  if not path.is_file():abort(404)
  return send_file(path,mimetype={"png":"image/png","jpg":"image/jpeg","webp":"image/webp"}[ext],max_age=300)

 @app.post("/settings/business/logo",endpoint="business_logo")
 @admin_required
 def business_logo():
  row=settings();business=dict(DEFAULTS["business"]);business.update(row.business or {});old=business.get("logo_ext","");action=request.form.get("action","upload")
  if action=="remove":
   if old:
    path=logo_path(g.web_user.company_id,old)
    if path.is_file():path.unlink()
   business["logo_ext"]=""
  else:
   upload=request.files.get("logo");data=upload.read(2*1024*1024+1) if upload else b""
   if not data or len(data)>2*1024*1024:abort(422,"Logo is required and must not exceed 2 MiB")
   ext="png" if data.startswith(b"\x89PNG\r\n\x1a\n") else "jpg" if data.startswith(b"\xff\xd8\xff") else "webp" if data[:4]==b"RIFF" and data[8:12]==b"WEBP" else ""
   if not ext:abort(422,"Logo must be a valid PNG, JPG, or WebP image")
   folder=logo_root()/str(g.web_user.company_id);folder.mkdir(parents=True,exist_ok=True);logo_path(g.web_user.company_id,ext).write_bytes(data)
   if old and old!=ext:
    stale=logo_path(g.web_user.company_id,old)
    if stale.is_file():stale.unlink()
   business["logo_ext"]=ext
  row.business=business;row.updated_at_utc=now_utc();row.updated_by_user_id=g.web_user.id;audit("COMPANY_LOGO_"+("REMOVED" if action=="remove" else "CHANGED"),"SETTINGS","COMPANY",g.web_user.company_id);db().commit();return redirect(url_for("settings_section",section="business"))

 @app.route("/settings/branches",methods=["GET","POST"],endpoint="branches_admin")
 @admin_required
 def branches_admin():
  if request.method=="POST":
   name=request.form.get("name","").strip()[:200];code=request.form.get("code","").strip().upper()[:40]
   if not name:abort(422,"Branch name required")
   if code and db().scalar(select(Branch.id).where(Branch.company_id==g.web_user.company_id,Branch.code==code)):abort(409,"Branch code already exists")
   row=Branch(company_id=g.web_user.company_id,global_id=str(__import__('uuid').uuid4()),name=name,code=code,phone=request.form.get("phone","")[:50],address=request.form.get("address","")[:1000],city=request.form.get("city","")[:100],is_active=True);db().add(row)
   try:db().flush()
   except IntegrityError:db().rollback();abort(409,"Branch code already exists")
   audit("BRANCH_CREATED","BRANCH","BRANCH",row.global_id,{"name":name,"code":code},row.id);db().commit();return redirect(url_for("branches_admin"))
  q=request.args.get("q","").strip()[:120];filters=[Branch.company_id==g.web_user.company_id]
  if q:filters.append(or_(Branch.name.ilike("%"+q+"%"),Branch.code.ilike("%"+q+"%"),Branch.city.ilike("%"+q+"%")))
  result=page_result(db(),select(Branch).where(*filters).order_by(Branch.name,Branch.id),select(func.count()).select_from(Branch).where(*filters));return render_template("branches_admin.html",result=result)

 @app.post("/settings/branches/<int:row_id>")
 @admin_required
 def branch_edit(row_id):
  row=db().scalar(select(Branch).where(Branch.id==row_id,Branch.company_id==g.web_user.company_id).with_for_update())
  if not row:abort(404)
  old={"name":row.name,"code":row.code};row.name=request.form.get("name",row.name).strip()[:200];row.code=request.form.get("code",row.code).strip().upper()[:40];row.phone=request.form.get("phone",row.phone)[:50];row.address=request.form.get("address",row.address)[:1000];row.city=request.form.get("city",row.city)[:100]
  if row.code and db().scalar(select(Branch.id).where(Branch.company_id==g.web_user.company_id,Branch.code==row.code,Branch.id!=row.id)):abort(409,"Branch code already exists")
  try:audit("BRANCH_CHANGED","BRANCH","BRANCH",row.global_id,{"old":old,"new":{"name":row.name,"code":row.code}},row.id);db().commit()
  except IntegrityError:db().rollback();abort(409,"Branch code already exists")
  return redirect(url_for("branches_admin"))

 @app.post("/settings/branches/<int:row_id>/toggle")
 @admin_required
 def branch_toggle(row_id):
  row=db().scalar(select(Branch).where(Branch.id==row_id,Branch.company_id==g.web_user.company_id).with_for_update())
  if not row:abort(404)
  row.is_active=not row.is_active;audit("BRANCH_REACTIVATED" if row.is_active else "BRANCH_ARCHIVED","BRANCH","BRANCH",row.global_id,{"active":row.is_active},row.id);db().commit();return redirect(url_for("branches_admin"))

 @app.get("/settings/terminals")
 @admin_required
 def terminals_admin():
  q=request.args.get("q","").strip()[:120];filters=[CloudTerminal.company_id==g.web_user.company_id]
  if q:filters.append(or_(CloudTerminal.name.ilike("%"+q+"%"),CloudTerminal.terminal_uuid.ilike("%"+q+"%")))
  result=page_result(db(),select(CloudTerminal).where(*filters).order_by(CloudTerminal.last_seen_at_utc.desc(),CloudTerminal.id.desc()),select(func.count()).select_from(CloudTerminal).where(*filters));return render_template("terminals_admin.html",result=result)

 @app.post("/settings/terminals/<int:row_id>")
 @admin_required
 def terminal_change(row_id):
  row=db().scalar(select(CloudTerminal).where(CloudTerminal.id==row_id,CloudTerminal.company_id==g.web_user.company_id).with_for_update())
  if not row:abort(404)
  action=request.form.get("action");row.name=request.form.get("name",row.name).strip()[:160]
  if action=="toggle":row.is_active=not row.is_active
  audit("TERMINAL_CHANGED","SECURITY","TERMINAL",row.terminal_uuid,{"active":row.is_active,"name":row.name},row.branch_id);db().commit();return redirect(url_for("terminals_admin"))

 def retention_cutoff(now):
  month=now.month-2;year=now.year
  while month<=0:month+=12;year-=1
  return datetime(year,month,1,tzinfo=timezone.utc)
 @app.get("/settings/activity")
 @admin_required
 def activity_admin():
  db().query(SecurityAudit).filter(SecurityAudit.company_id==g.web_user.company_id,SecurityAudit.created_at_utc<retention_cutoff(now_utc())).delete(synchronize_session=False);db().commit()
  f=[SecurityAudit.company_id==g.web_user.company_id];q=request.args.get("q","").strip()[:120];action=request.args.get("action","")[:60];module=request.args.get("module","")[:40];branch=request.args.get("branch_id",type=int);date_from=request.args.get("date_from","");date_to=request.args.get("date_to","")
  if q:f.append(or_(SecurityAudit.username.ilike("%"+q+"%"),SecurityAudit.action.ilike("%"+q+"%"),SecurityAudit.entity_reference.ilike("%"+q+"%")))
  if action:f.append(SecurityAudit.action==action)
  if module:f.append(SecurityAudit.module==module)
  if branch:f.append(SecurityAudit.branch_id==branch)
  try:
   if date_from:f.append(SecurityAudit.created_at_utc>=datetime.fromisoformat(date_from).replace(tzinfo=timezone.utc))
   if date_to:f.append(SecurityAudit.created_at_utc<datetime.fromisoformat(date_to).replace(tzinfo=timezone.utc)+timedelta(days=1))
  except ValueError:abort(422,"Invalid activity date")
  result=page_result(db(),select(SecurityAudit).where(*f).order_by(SecurityAudit.created_at_utc.desc(),SecurityAudit.id.desc()),select(func.count()).select_from(SecurityAudit).where(*f));branches=db().scalars(select(Branch).where(Branch.company_id==g.web_user.company_id).order_by(Branch.name)).all();return render_template("activity_admin.html",result=result,branches=branches)

 @app.get("/settings/system")
 @admin_required
 def system_info():
  version=db().execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none() if inspect(db().get_bind()).has_table("alembic_version") else "metadata-only test database";counts={"users":db().scalar(select(func.count()).select_from(CloudUser).where(CloudUser.company_id==g.web_user.company_id)),"products":db().scalar(select(func.count()).select_from(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT")),"transactions":db().scalar(select(func.count()).select_from(FinancialProjection).where(FinancialProjection.company_id==g.web_user.company_id)),"terminals":db().scalar(select(func.count()).select_from(CloudTerminal).where(CloudTerminal.company_id==g.web_user.company_id))};company=db().get(Company,g.web_user.company_id);return render_template("system_info.html",company=company,version=version,counts=counts)

 return settings,audit
