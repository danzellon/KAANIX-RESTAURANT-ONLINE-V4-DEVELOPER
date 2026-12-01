"""Cloud-only vendor payables and draft/post purchase workflow."""
import csv,io,uuid
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
from flask import Response,abort,flash,g,jsonify,redirect,render_template,request,url_for
from sqlalchemy import func,or_,select
from sqlalchemy.exc import IntegrityError
from .models import (Branch,CloudPurchaseDraft,CloudPurchaseDraftLine,FinancialLine,FinancialProjection,
    InventoryAudit,MasterProjection,PurchasePostRequest,StockMovement,VendorLedgerEntry,VendorPaymentRequest,now_utc)
from .receipt_sharing import balance_whatsapp_message,whatsapp_handoff_url
from .document_numbers import next_document_number

WRITES={"OWNER","ADMIN","MANAGER"};ADMINS={"OWNER","ADMIN"};METHODS={"CASH","ONLINE","CHEQUE"}
class VendorError(ValueError):pass
def cash(v,label="amount"):
    try:r=Decimal(str(v or 0)).quantize(Decimal(".01"))
    except (InvalidOperation,TypeError,ValueError):raise VendorError("Invalid "+label)
    if not r.is_finite():raise VendorError("Invalid "+label)
    return r
def payable(db,company,gid,ids=None):
    f=[VendorLedgerEntry.company_id==company,VendorLedgerEntry.vendor_global_id==gid]
    if ids is not None:f.append(VendorLedgerEntry.branch_id.in_(ids))
    debit,credit=db.execute(select(func.coalesce(func.sum(VendorLedgerEntry.debit),0),func.coalesce(func.sum(VendorLedgerEntry.credit),0)).where(*f)).one();return cash(credit)-cash(debit)

def register_vendor_routes(app,db,login_required,branch_ids,page_result):
    def canwrite():
        if g.web_user.role not in WRITES:abort(403)
    def branches():return db().scalars(select(Branch).where(Branch.company_id==g.web_user.company_id,Branch.id.in_(branch_ids(g.web_user))).order_by(Branch.name)).all()
    def vendor(row_id=None,gid=None,lock=False,active=False):
        s=select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="VENDOR")
        s=s.where(MasterProjection.id==row_id) if row_id else s.where(MasterProjection.global_id==gid)
        if active:s=s.where(MasterProjection.is_active.is_(True))
        row=db().scalar(s.with_for_update() if lock else s)
        if not row:abort(404)
        return row
    def audit(action,row,branch=None,details=None):db().add(InventoryAudit(company_id=g.web_user.company_id,branch_id=branch,user_id=g.web_user.id,action=action,entity_type="VENDOR" if isinstance(row,MasterProjection) else "PURCHASE",entity_global_id=row.global_id,details=details or {},created_at_utc=now_utc()))
    def attrs(old=None):
        a=dict(old or {});name=request.form.get("name","").strip()[:250];phone=request.form.get("phone","").strip()[:40]
        if not name or not phone:raise VendorError("Vendor name and phone are required")
        a.update(vendor_code=request.form.get("vendor_code","").strip()[:80],phone=phone,mobile=phone,contact=request.form.get("contact_person","").strip()[:120],alternate_phone=request.form.get("alternate_phone","").strip()[:40],email=request.form.get("email","").strip()[:254],address=request.form.get("address","").strip()[:500],city=request.form.get("city","").strip()[:100],ntn=request.form.get("ntn","").strip()[:80],notes=request.form.get("notes","").strip()[:1000]);a.pop("outstanding",None);return name,a

    @app.get("/api/purchases/vendors")
    @login_required
    def purchase_vendor_search():
        q=request.args.get("q","").strip()[:120]
        if len(q)<2:return jsonify(items=[])
        m="%"+q+"%";rows=db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="VENDOR",MasterProjection.is_active.is_(True),or_(MasterProjection.name.ilike(m),MasterProjection.attributes["phone"].as_string().ilike(m),MasterProjection.attributes["vendor_code"].as_string().ilike(m))).order_by(MasterProjection.name,MasterProjection.id).limit(20)).all()
        return jsonify(items=[{"id":x.global_id,"name":x.name,"detail":((x.attributes or {}).get("phone","")+" · "+(x.attributes or {}).get("vendor_code","")).strip(" ·")} for x in rows])

    @app.get("/api/purchases/products")
    @login_required
    def purchase_product_search():
        q=request.args.get("q","").strip()[:120]
        if len(q)<2:return jsonify(items=[])
        m="%"+q+"%";barcode=MasterProjection.attributes["barcode"].as_string();rows=db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.is_active.is_(True),or_(MasterProjection.name.ilike(m),barcode.ilike(m),MasterProjection.attributes["category"].as_string().ilike(m))).order_by((barcode==q).desc(),MasterProjection.name,MasterProjection.id).limit(20)).all()
        return jsonify(items=[{"id":x.global_id,"name":x.name,"detail":((x.attributes or {}).get("barcode","")+" · "+(x.attributes or {}).get("category","General")).strip(" ·"),"purchase_rate":(x.attributes or {}).get("purchase_price",0),"sale_price":(x.attributes or {}).get("selling_price",0),"quantity_step":str((x.attributes or {}).get("quantity_step") or ("0.0001" if (x.attributes or {}).get("allow_fractional") else "1"))} for x in rows])

    @app.get("/vendors",endpoint="vendors_page")
    @login_required
    def vendor_list():
        f=[MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="VENDOR"];q=request.args.get("q","").strip()[:120];status=request.args.get("active","")
        if q:
            m="%"+q+"%";f.append(or_(MasterProjection.name.ilike(m),MasterProjection.global_id.ilike(m),MasterProjection.attributes["phone"].as_string().ilike(m),MasterProjection.attributes["vendor_code"].as_string().ilike(m),MasterProjection.attributes["contact"].as_string().ilike(m)))
        if status=="active":f.append(MasterProjection.is_active.is_(True))
        elif status=="archived":f.append(MasterProjection.is_active.is_(False))
        result=page_result(db(),select(MasterProjection).where(*f).order_by(MasterProjection.name,MasterProjection.id),select(func.count()).select_from(MasterProjection).where(*f));balances={x.global_id:payable(db(),g.web_user.company_id,x.global_id) for x in result["rows"]}
        return render_template("vendors.html",result=result,balances=balances,branches=branches(),can_write=g.web_user.role in WRITES)

    @app.route("/vendors/new",methods=["GET","POST"])
    @login_required
    def vendor_create():
        canwrite();bs=branches();as_json=request.accept_mimetypes.best=="application/json"
        if request.method=="GET":return render_template("vendor_form.html",vendor=None,branches=bs)
        try:
            name,a=attrs();bid=int(request.form.get("branch_id"));
            if bid not in {b.id for b in bs}:raise PermissionError()
            if not a["vendor_code"]:a["vendor_code"]="VEN-"+uuid.uuid4().hex[:8].upper()
            row=MasterProjection(company_id=g.web_user.company_id,branch_id=bid,entity_type="VENDOR",global_id=str(uuid.uuid4()),name=name,attributes=a,is_active=True,updated_at_utc=now_utc());db().add(row);db().flush();audit("VENDOR_CREATED",row,bid)
            opening=cash(request.form.get("opening_balance",0),"opening payable")
            if opening<0:raise VendorError("Opening payable cannot be negative")
            if opening:
                opening_number=next_document_number(db(),g.web_user.company_id,bid,"VENDOR_OPENING","VOP-")
                db().add(VendorLedgerEntry(company_id=g.web_user.company_id,branch_id=bid,vendor_global_id=row.global_id,entry_type="OPENING_BALANCE",display_number=opening_number,reference=opening_number,description="Opening payable",debit=0,credit=opening,payment_method="",notes="",occurred_at_utc=now_utc(),created_at_utc=now_utc(),created_by_user_id=g.web_user.id));audit("VENDOR_OPENING_PAYABLE_CREATED",row,bid,{"amount":str(opening)})
            db().commit()
            if as_json:flash(f"Vendor {row.name} added.","success");return jsonify(url=url_for("vendors_page"))
            return redirect(url_for("vendor_detail",row_id=row.id))
        except PermissionError:db().rollback();abort(403)
        except (VendorError,ValueError) as e:
            db().rollback()
            if as_json:return jsonify(error=str(e)),422
            flash(str(e),"error");return render_template("vendor_form.html",vendor=None,branches=bs),422

    @app.route("/vendors/<int:row_id>/edit",methods=["GET","POST"])
    @login_required
    def vendor_edit(row_id):
        canwrite();row=vendor(row_id=row_id,lock=request.method=="POST");bs=branches()
        if request.method=="GET":return render_template("vendor_form.html",vendor=row,branches=bs)
        try:name,a=attrs(row.attributes);before={"name":row.name,"attributes":row.attributes};row.name=name;row.attributes=a;row.updated_at_utc=now_utc();audit("VENDOR_EDITED",row,details={"before":before,"after":a});db().commit();return redirect(url_for("vendor_detail",row_id=row.id))
        except VendorError as e:db().rollback();flash(str(e),"error");return render_template("vendor_form.html",vendor=row,branches=bs),422

    @app.post("/vendors/<int:row_id>/toggle")
    @login_required
    def vendor_toggle(row_id):canwrite();row=vendor(row_id=row_id,lock=True);row.is_active=not row.is_active;audit("VENDOR_REACTIVATED" if row.is_active else "VENDOR_ARCHIVED",row);db().commit();return redirect(url_for("vendor_detail",row_id=row.id))

    @app.get("/vendors/<int:row_id>")
    @login_required
    def vendor_detail(row_id):
        row=vendor(row_id=row_id);f=[VendorLedgerEntry.company_id==g.web_user.company_id,VendorLedgerEntry.vendor_global_id==row.global_id,VendorLedgerEntry.branch_id.in_(branch_ids(g.web_user))];result=page_result(db(),select(VendorLedgerEntry).where(*f).order_by(VendorLedgerEntry.occurred_at_utc.desc(),VendorLedgerEntry.id.desc()),select(func.count()).select_from(VendorLedgerEntry).where(*f));total_credit,total_debit=db().execute(select(func.coalesce(func.sum(VendorLedgerEntry.credit),0),func.coalesce(func.sum(VendorLedgerEntry.debit),0)).where(VendorLedgerEntry.company_id==g.web_user.company_id,VendorLedgerEntry.vendor_global_id==row.global_id)).one()
        business=dict((g.get("company_settings").business if g.get("company_settings") else {}) or {});phone=(row.attributes or {}).get("phone") or (row.attributes or {}).get("mobile") or "";shares={}
        for entry in result["rows"]:
            if entry.entry_type=="PAYMENT_MADE":
                credit_sum,debit_sum=db().execute(select(func.coalesce(func.sum(VendorLedgerEntry.credit),0),func.coalesce(func.sum(VendorLedgerEntry.debit),0)).where(VendorLedgerEntry.company_id==g.web_user.company_id,VendorLedgerEntry.vendor_global_id==row.global_id,VendorLedgerEntry.branch_id.in_(branch_ids(g.web_user)),or_(VendorLedgerEntry.occurred_at_utc<entry.occurred_at_utc,(VendorLedgerEntry.occurred_at_utc==entry.occurred_at_utc)&(VendorLedgerEntry.id<=entry.id)))).one();remaining=cash(credit_sum)-cash(debit_sum);previous=remaining+cash(entry.debit);message=balance_whatsapp_message(business.get("legal_name") or "KAANIX","Vendor",row.name,entry.display_number or entry.reference,entry.occurred_at_utc,"Payment Made",entry.debit,previous,remaining,business.get("currency_symbol") or "Rs");shares[entry.id]=whatsapp_handoff_url(phone,message)
        return render_template("vendor_detail.html",vendor=row,result=result,branches=branches(),outstanding=cash(total_credit)-cash(total_debit),total_purchases=total_credit,total_payments=total_debit,payment_shares=shares,can_write=g.web_user.role in WRITES,can_reverse=g.web_user.role in ADMINS)

    @app.get("/vendors/<int:row_id>/statement")
    @login_required
    def vendor_statement(row_id):
        row=vendor(row_id=row_id);f=[VendorLedgerEntry.company_id==g.web_user.company_id,VendorLedgerEntry.vendor_global_id==row.global_id,VendorLedgerEntry.branch_id.in_(branch_ids(g.web_user))];kind=request.args.get("entry_type","")
        if kind:f.append(VendorLedgerEntry.entry_type==kind)
        entries=db().scalars(select(VendorLedgerEntry).where(*f).order_by(VendorLedgerEntry.occurred_at_utc,VendorLedgerEntry.id)).all();balance=Decimal("0");rows=[]
        for entry in entries:balance+=cash(entry.credit)-cash(entry.debit);rows.append((entry,balance))
        business=dict((g.get("company_settings").business if g.get("company_settings") else {}) or {});phone=(row.attributes or {}).get("phone") or (row.attributes or {}).get("mobile") or "";message=balance_whatsapp_message(business.get("legal_name") or "KAANIX","Vendor",row.name,"STATEMENT",now_utc(),"Current Payable",balance,0,balance,business.get("currency_symbol") or "Rs")
        return render_template("vendor_statement.html",vendor=row,rows=rows,closing=balance,whatsapp_url=whatsapp_handoff_url(phone,message))

    @app.get("/vendors/<int:row_id>/statement.csv")
    @login_required
    def vendor_statement_csv(row_id):
        row=vendor(row_id=row_id);entries=db().scalars(select(VendorLedgerEntry).where(VendorLedgerEntry.company_id==g.web_user.company_id,VendorLedgerEntry.vendor_global_id==row.global_id,VendorLedgerEntry.branch_id.in_(branch_ids(g.web_user))).order_by(VendorLedgerEntry.occurred_at_utc,VendorLedgerEntry.id)).all();out=io.StringIO();w=csv.writer(out);w.writerow(["Date","Document","Payment Reference","Description","Debit","Credit","Balance"]);balance=Decimal("0")
        for e in entries:
            balance+=cash(e.credit)-cash(e.debit);document=e.display_number or ("Opening balance" if e.entry_type=="OPENING_BALANCE" else e.reference);w.writerow([e.occurred_at_utc.isoformat(),document,e.reference if e.display_number and e.reference!=e.display_number else "",e.description,e.debit,e.credit,balance])
        vendor_code=str((row.attributes or {}).get("vendor_code") or f"vendor-{row.id}")
        return Response(out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":f'attachment; filename="{vendor_code}-vendor-statement.csv"'})

    @app.post("/vendors/<int:row_id>/payments")
    @login_required
    def vendor_payment(row_id):
        canwrite();row=vendor(row_id=row_id,lock=True,active=True);key=request.form.get("idempotency_key","")[:100];existing=db().scalar(select(VendorPaymentRequest).where(VendorPaymentRequest.company_id==g.web_user.company_id,VendorPaymentRequest.idempotency_key==key))
        if existing:return redirect(url_for("vendor_detail",row_id=row.id))
        try:
            bid=int(request.form.get("branch_id"));amount=cash(request.form.get("amount"));method=request.form.get("payment_method","CASH").upper()
            if bid not in branch_ids(g.web_user):raise PermissionError()
            if amount<=0 or amount>payable(db(),g.web_user.company_id,row.global_id):raise VendorError("Payment must be positive and cannot exceed outstanding payable")
            if method not in METHODS:raise VendorError("Unsupported payment method")
            display_number=next_document_number(db(),g.web_user.company_id,bid,"VENDOR_PAYMENT","VPAY-");ref=request.form.get("reference","").strip()[:100] or display_number;entry=VendorLedgerEntry(company_id=g.web_user.company_id,branch_id=bid,vendor_global_id=row.global_id,entry_type="PAYMENT_MADE",reference=ref,display_number=display_number,description="Vendor payment",debit=amount,credit=0,payment_method=method,notes=request.form.get("notes","")[:1000],occurred_at_utc=now_utc(),created_at_utc=now_utc(),created_by_user_id=g.web_user.id);db().add(entry);db().flush();db().add(VendorPaymentRequest(company_id=g.web_user.company_id,user_id=g.web_user.id,idempotency_key=key,ledger_entry_id=entry.id,created_at_utc=now_utc()));audit("VENDOR_PAYMENT_MADE",row,bid,{"amount":str(amount),"reference":display_number,"payment_reference":ref});db().commit();return redirect(url_for("vendor_detail",row_id=row.id))
        except PermissionError:db().rollback();abort(403)
        except VendorError as e:db().rollback();flash(str(e),"error");return redirect(url_for("vendor_detail",row_id=row.id))

    @app.post("/vendors/<int:row_id>/ledger/<int:entry_id>/reverse")
    @login_required
    def vendor_payment_reverse(row_id,entry_id):
        if g.web_user.role not in ADMINS:abort(403)
        row=vendor(row_id=row_id,lock=True);reason=request.form.get("reason","").strip()[:500]
        if not reason:abort(422)
        original=db().scalar(select(VendorLedgerEntry).where(VendorLedgerEntry.id==entry_id,VendorLedgerEntry.company_id==g.web_user.company_id,VendorLedgerEntry.vendor_global_id==row.global_id,VendorLedgerEntry.entry_type=="PAYMENT_MADE").with_for_update())
        if not original:abort(404)
        if db().scalar(select(VendorLedgerEntry.id).where(VendorLedgerEntry.reversal_of_id==entry_id)):abort(422)
        db().add(VendorLedgerEntry(company_id=g.web_user.company_id,branch_id=original.branch_id,vendor_global_id=row.global_id,entry_type="PAYMENT_REVERSAL",reference=next_document_number(db(),g.web_user.company_id,original.branch_id,"VENDOR_PAYMENT_REVERSAL","VPR-"),description="Payment reversal: "+original.reference,debit=0,credit=original.debit,payment_method=original.payment_method,notes=reason,occurred_at_utc=now_utc(),created_at_utc=now_utc(),created_by_user_id=g.web_user.id,reversal_of_id=original.id));audit("VENDOR_PAYMENT_REVERSED",row,original.branch_id,{"reason":reason});db().commit();return redirect(url_for("vendor_detail",row_id=row.id))

    def save_draft(row=None):
        bid=int(request.form.get("branch_id"));
        if bid not in branch_ids(g.web_user):raise PermissionError()
        ven=vendor(gid=request.form.get("vendor_global_id"),active=True);products=request.form.getlist("product_global_id");quantities=request.form.getlist("quantity");rates=request.form.getlist("purchase_rate");focs=request.form.getlist("foc_quantity") or ["0"]*len(products);sale_prices=request.form.getlist("sale_price") or ["0"]*len(products);discounts=request.form.getlist("line_discount_percent") or ["0"]*len(products);updates=set(request.form.getlist("update_sale_price"))
        if not products or not all(len(x)==len(products) for x in (quantities,focs,rates,sale_prices,discounts)):raise VendorError("At least one valid purchase line is required")
        lines=[];subtotal=Decimal("0")
        for index,(gid,q,foc,r,sale_price,disc) in enumerate(zip(products,quantities,focs,rates,sale_prices,discounts)):
            product=db().scalar(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.global_id==gid,MasterProjection.is_active.is_(True)))
            qty=cash(q,"quantity");foc_qty=cash(foc,"FOC quantity");rate=cash(r,"purchase rate");selling=cash(sale_price,"sale price");discount_percent=cash(disc,"line discount")
            if not product or qty<=0 or foc_qty<0 or rate<0 or selling<0 or discount_percent<0 or discount_percent>100:raise VendorError("Invalid purchase line")
            amount=(qty*rate*(Decimal("1")-discount_percent/Decimal("100"))).quantize(Decimal(".01"));subtotal+=amount;lines.append((product,qty,foc_qty,rate,selling,discount_percent,str(index) in updates,amount))
        discount=cash(request.form.get("discount",0));paid=cash(request.form.get("amount_paid",0));grand=subtotal-discount
        if discount<0 or discount>subtotal or paid<0 or paid>grand:raise VendorError("Invalid discount or amount paid")
        now=now_utc()
        if row is None:row=CloudPurchaseDraft(company_id=g.web_user.company_id,branch_id=bid,vendor_global_id=ven.global_id,global_id=str(uuid.uuid4()),purchase_number=next_document_number(db(),g.web_user.company_id,bid,"PURCHASE","PUR-"),created_by_user_id=g.web_user.id,created_at_utc=now,status="DRAFT")
        row.branch_id=bid;row.vendor_global_id=ven.global_id;row.supplier_reference=request.form.get("supplier_reference","")[:100];row.purchase_date=now;row.notes=request.form.get("notes","")[:1000];row.discount=discount;row.amount_paid=paid;row.payment_method=request.form.get("payment_method","CASH").upper();row.subtotal=subtotal;row.grand_total=grand;row.updated_at_utc=now;db().add(row);db().flush();db().query(CloudPurchaseDraftLine).filter_by(purchase_id=row.id).delete()
        for p,q,foc,r,selling,disc,update_price,a in lines:db().add(CloudPurchaseDraftLine(purchase_id=row.id,product_global_id=p.global_id,product_name=p.name,quantity=q,foc_quantity=foc,purchase_rate=r,sale_price=selling,discount_percent=disc,update_sale_price=update_price,line_amount=a))
        audit("PURCHASE_DRAFT_CREATED" if not row.posted_at_utc else "PURCHASE_DRAFT_EDITED",row,bid);db().commit();return row

    @app.route("/purchases/new",methods=["GET","POST"])
    @login_required
    def purchase_create():
        canwrite();as_json=request.accept_mimetypes.best=="application/json"
        if request.method=="POST":
            try:
                target=url_for("purchase_detail_v4",row_id=save_draft().id)
                return jsonify(url=target) if as_json else redirect(target)
            except PermissionError:db().rollback();abort(403)
            except VendorError as e:
                db().rollback()
                if as_json:return jsonify(error=str(e)),422
                flash(str(e),"error")
        selected=vendor(gid=request.args.get("vendor_global_id")) if request.args.get("vendor_global_id") else None;return render_template("purchase_form.html",purchase=None,lines=[],branches=branches(),vendors=[],products=[],selected_vendor=selected)

    @app.route("/purchases/<int:row_id>/edit",methods=["GET","POST"])
    @login_required
    def purchase_edit_v4(row_id):
        canwrite();row=db().scalar(select(CloudPurchaseDraft).where(CloudPurchaseDraft.id==row_id,CloudPurchaseDraft.company_id==g.web_user.company_id,CloudPurchaseDraft.branch_id.in_(branch_ids(g.web_user))).with_for_update())
        if not row:abort(404)
        if row.status!="DRAFT":abort(422,"Posted purchases are immutable")
        if request.method=="POST":
            try:return redirect(url_for("purchase_detail_v4",row_id=save_draft(row).id))
            except PermissionError:db().rollback();abort(403)
            except VendorError as e:db().rollback();flash(str(e),"error")
        lines=db().scalars(select(CloudPurchaseDraftLine).where(CloudPurchaseDraftLine.purchase_id==row.id)).all();return render_template("purchase_form.html",purchase=row,lines=lines,branches=branches(),vendors=[],products=[],selected_vendor=vendor(gid=row.vendor_global_id))

    @app.get("/purchases",endpoint="purchases_page")
    @login_required
    def purchases_list():
        # The connected workflow is the default even for a new tenant.  The
        # legacy read-only projection remains available only for explicit
        # compatibility review and must never hide the New Purchase action.
        if request.args.get("legacy")=="1" and not db().scalar(select(func.count()).select_from(CloudPurchaseDraft).where(CloudPurchaseDraft.company_id==g.web_user.company_id)):
            legacy=[FinancialProjection.company_id==g.web_user.company_id,FinancialProjection.branch_id.in_(branch_ids(g.web_user)),FinancialProjection.entity_type=="PURCHASE"];q=request.args.get("q","").strip()[:120]
            if q:
                m="%"+q+"%";legacy.append(or_(FinancialProjection.document_number.ilike(m),FinancialProjection.global_id.ilike(m),FinancialProjection.projection["vendor_name"].as_string().ilike(m),FinancialProjection.projection["reference"].as_string().ilike(m)))
            result=page_result(db(),select(FinancialProjection).where(*legacy).order_by(FinancialProjection.updated_at_utc.desc(),FinancialProjection.id.desc()),select(func.count()).select_from(FinancialProjection).where(*legacy));branch_names={b.id:b.name for b in branches()};return render_template("financial_list.html",result=result,title="Purchases",kind="PURCHASE",branches=branch_names,devices={},allowed_branches=list(branch_names.items()))
        f=[CloudPurchaseDraft.company_id==g.web_user.company_id,CloudPurchaseDraft.branch_id.in_(branch_ids(g.web_user))];q=request.args.get("q","").strip()[:120];status=request.args.get("status","")
        if q:
            m="%"+q+"%";f.append(or_(CloudPurchaseDraft.purchase_number.ilike(m),CloudPurchaseDraft.supplier_reference.ilike(m),CloudPurchaseDraft.global_id.ilike(m)))
        if status:f.append(CloudPurchaseDraft.status==status)
        result=page_result(db(),select(CloudPurchaseDraft).where(*f).order_by(CloudPurchaseDraft.purchase_date.desc(),CloudPurchaseDraft.id.desc()),select(func.count()).select_from(CloudPurchaseDraft).where(*f));names={v.global_id:v.name for v in db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="VENDOR")).all()};return render_template("purchases.html",result=result,vendors=names,branches=branches(),can_write=g.web_user.role in WRITES)

    @app.get("/purchases/<int:row_id>",endpoint="purchase_detail_v4")
    @login_required
    def purchase_detail(row_id):
        row=db().scalar(select(CloudPurchaseDraft).where(CloudPurchaseDraft.id==row_id,CloudPurchaseDraft.company_id==g.web_user.company_id,CloudPurchaseDraft.branch_id.in_(branch_ids(g.web_user))))
        if not row:abort(404)
        return render_template("purchase_detail_v4.html",purchase=row,lines=db().scalars(select(CloudPurchaseDraftLine).where(CloudPurchaseDraftLine.purchase_id==row.id)).all(),vendor=vendor(gid=row.vendor_global_id),can_post=g.web_user.role in WRITES and row.status=="DRAFT")

    @app.post("/purchases/<int:row_id>/post")
    @login_required
    def purchase_post(row_id):
        canwrite();key=request.form.get("idempotency_key","")[:100];row=db().scalar(select(CloudPurchaseDraft).where(CloudPurchaseDraft.id==row_id,CloudPurchaseDraft.company_id==g.web_user.company_id).with_for_update())
        if not row:abort(404)
        if row.branch_id not in branch_ids(g.web_user):abort(403)
        if row.status!="DRAFT":return redirect(url_for("purchase_detail_v4",row_id=row.id))
        if db().scalar(select(PurchasePostRequest.id).where(PurchasePostRequest.purchase_id==row.id)):return redirect(url_for("purchase_detail_v4",row_id=row.id))
        ven=vendor(gid=row.vendor_global_id,lock=True,active=True);lines=db().scalars(select(CloudPurchaseDraftLine).where(CloudPurchaseDraftLine.purchase_id==row.id).order_by(CloudPurchaseDraftLine.product_global_id).with_for_update()).all();now=now_utc();projected=[]
        for line in lines:
            product=db().scalar(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.global_id==line.product_global_id).with_for_update());old=str((product.attributes or {}).get("purchase_price",0));a=dict(product.attributes or {});a["purchase_price"]=str(line.purchase_rate)
            if line.update_sale_price:a["selling_price"]=str(line.sale_price)
            product.attributes=a;product.updated_at_utc=now;received=Decimal(str(line.quantity))+Decimal(str(line.foc_quantity))
            db().add(StockMovement(company_id=g.web_user.company_id,branch_id=row.branch_id,event_id=row.global_id,product_global_id=line.product_global_id,movement_type="PURCHASE",quantity_delta=received,occurred_at_utc=now,metadata_json={"purchase_number":row.purchase_number,"purchase_rate":str(line.purchase_rate),"foc_quantity":str(line.foc_quantity),"vendor_global_id":ven.global_id}));data={"product_name":line.product_name,"quantity":str(line.quantity),"foc_quantity":str(line.foc_quantity),"received_quantity":str(received),"purchase_rate":str(line.purchase_rate),"sale_price":str(line.sale_price),"discount_percent":str(line.discount_percent),"line_amount":str(line.line_amount)};projected.append(data);db().add(FinancialLine(company_id=g.web_user.company_id,parent_type="PURCHASE",parent_global_id=row.global_id,line_global_id=str(uuid.uuid4()),product_global_id=line.product_global_id,quantity=received,amount=line.line_amount,data=data));audit("PURCHASE_PRICE_UPDATED",row,row.branch_id,{"product_global_id":line.product_global_id,"from":old,"to":str(line.purchase_rate),"sale_price_updated":bool(line.update_sale_price)})
        db().add(VendorLedgerEntry(company_id=g.web_user.company_id,branch_id=row.branch_id,vendor_global_id=ven.global_id,entry_type="PURCHASE",reference=row.purchase_number,description="Posted purchase bill",debit=0,credit=row.grand_total,payment_method="",notes=row.notes,occurred_at_utc=now,created_at_utc=now,created_by_user_id=g.web_user.id))
        if row.amount_paid:db().add(VendorLedgerEntry(company_id=g.web_user.company_id,branch_id=row.branch_id,vendor_global_id=ven.global_id,entry_type="PAYMENT_MADE",reference=row.purchase_number+"-PAID",description="Payment with purchase",debit=row.amount_paid,credit=0,payment_method=row.payment_method,notes=row.notes,occurred_at_utc=now,created_at_utc=now,created_by_user_id=g.web_user.id))
        status="PAID" if cash(row.amount_paid)==cash(row.grand_total) else "PARTIALLY_PAID" if row.amount_paid else "POSTED";db().add(FinancialProjection(company_id=g.web_user.company_id,branch_id=row.branch_id,entity_type="PURCHASE",global_id=row.global_id,status=status,document_number=row.purchase_number,amount=row.grand_total,projection={"vendor_global_id":ven.global_id,"vendor_name":ven.name,"supplier_reference":row.supplier_reference,"subtotal":str(row.subtotal),"discount":str(row.discount),"amount_paid":str(row.amount_paid),"amount_payable":str(cash(row.grand_total)-cash(row.amount_paid)),"payment_method":row.payment_method,"lines":projected},updated_at_utc=now));row.status=status;row.posted_at_utc=now;row.posted_by_user_id=g.web_user.id;db().add(PurchasePostRequest(company_id=g.web_user.company_id,purchase_id=row.id,idempotency_key=key,created_at_utc=now));audit("PURCHASE_POSTED",row,row.branch_id,{"total":str(row.grand_total)});db().commit();return redirect(url_for("purchase_detail_v4",row_id=row.id))

    @app.get("/outstanding-vendors")
    @login_required
    def outstanding_vendors():
        ids=branch_ids(g.web_user);selected=request.args.get("branch_id",type=int)
        if selected and selected not in ids:abort(403)
        if selected:ids=[selected]
        ledger=select(VendorLedgerEntry.vendor_global_id,func.sum(VendorLedgerEntry.credit-VendorLedgerEntry.debit).label("outstanding"),func.max(VendorLedgerEntry.occurred_at_utc).label("last")).where(VendorLedgerEntry.company_id==g.web_user.company_id,VendorLedgerEntry.branch_id.in_(ids)).group_by(VendorLedgerEntry.vendor_global_id).subquery();f=[MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="VENDOR",ledger.c.outstanding>0];q=request.args.get("q","")
        if q:f.append(or_(MasterProjection.name.ilike("%"+q+"%"),MasterProjection.attributes["phone"].as_string().ilike("%"+q+"%")))
        stmt=select(MasterProjection,ledger.c.outstanding,ledger.c.last).join(ledger,ledger.c.vendor_global_id==MasterProjection.global_id).where(*f)
        if request.args.get("format")=="csv":
            out=io.StringIO();writer=csv.writer(out);writer.writerow(["Vendor","Mobile","Current Payable","Last Ledger Activity"])
            for vendor,outstanding,last in db().execute(stmt.order_by(ledger.c.outstanding.desc())):
                values=[vendor.name,(vendor.attributes or {}).get("phone",""),outstanding,last];writer.writerow(["'"+str(v) if str(v).startswith(("=","+","-","@")) else v for v in values])
            return Response("\ufeff"+out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":'attachment; filename="vendor-payables.csv"'})
        total=int(db().scalar(select(func.count()).select_from(stmt.subquery())) or 0);total_amount=db().scalar(select(func.coalesce(func.sum(ledger.c.outstanding),0)).select_from(MasterProjection).join(ledger,ledger.c.vendor_global_id==MasterProjection.global_id).where(*f)) or 0;page=max(1,request.args.get("page",1,type=int));per=request.args.get("per_page",25,type=int);per=per if per in {25,50,100} else 25;pages=max(1,(total+per-1)//per);page=min(page,pages);rows=db().execute(stmt.order_by(ledger.c.outstanding.desc(),MasterProjection.id).limit(per).offset((page-1)*per)).all();result={"rows":rows,"page":page,"pages":pages,"total":total,"per_page":per,"first":((page-1)*per+1 if total else 0),"last":min(page*per,total)};return render_template("outstanding_vendors.html",result=result,total=total_amount)
