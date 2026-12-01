"""Cloud-only customer master, Udhar ledger, payments, statements and outstanding view."""

import csv
import io
import uuid
from datetime import datetime, time, timezone
from decimal import Decimal

from flask import Response, abort, flash, g, jsonify, redirect, render_template, request, url_for
from sqlalchemy import func, or_, select

from .customer_credit import CreditValidationError, ledger_balance, money, post_payment
from .document_numbers import next_document_number
from .models import (Branch, CustomerLedgerEntry, InventoryAudit, MasterProjection, now_utc)
from .receipt_sharing import balance_whatsapp_message, whatsapp_handoff_url

WRITE_ROLES={"OWNER","ADMIN","MANAGER"}; ADMIN_ROLES={"OWNER","ADMIN"}


def register_customer_routes(app, db, login_required, branch_ids, page_result):
    def branches():
        ids=branch_ids(g.web_user)
        return db().scalars(select(Branch).where(Branch.company_id==g.web_user.company_id,
            Branch.id.in_(ids)).order_by(Branch.name,Branch.id)).all()
    def writable():
        if g.web_user.role not in WRITE_ROLES:abort(403)
    def customer(row_id,lock=False,active=False):
        stmt=select(MasterProjection).where(MasterProjection.id==row_id,
            MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER")
        if active:stmt=stmt.where(MasterProjection.is_active.is_(True))
        row=db().scalar(stmt.with_for_update() if lock else stmt)
        if not row:abort(404)
        return row
    def audit(action,row,branch_id=None,details=None):
        db().add(InventoryAudit(company_id=g.web_user.company_id,branch_id=branch_id,user_id=g.web_user.id,
            action=action,entity_type="CUSTOMER",entity_global_id=row.global_id,details=details or {},created_at_utc=now_utc()))
    def form_attributes(existing=None, values=None):
        values=values or request.form
        old=dict(existing or {})
        name=str(values.get("name","")).strip()[:250]
        mobile=str(values.get("mobile","")).strip()[:40]
        if not name or not mobile:raise CreditValidationError("Customer name and mobile number are required")
        limit=money(values.get("credit_limit",0),"credit limit")
        if limit<0:raise CreditValidationError("Credit limit cannot be negative")
        old.update(customer_code=str(values.get("customer_code","")).strip()[:80],mobile=mobile,contact=mobile,
            phone=mobile,alternate_phone=str(values.get("alternate_phone","")).strip()[:40],
            email=str(values.get("email","")).strip()[:254],address=str(values.get("address","")).strip()[:500],
            city=str(values.get("city","")).strip()[:100],notes=str(values.get("notes","")).strip()[:1000],
            credit_limit=str(limit))
        old.pop("outstanding",None)
        return name,old
    def create_customer(values):
        allowed=branches();name,attrs=form_attributes(values=values);branch_id=int(values.get("branch_id") or 0)
        if branch_id not in {b.id for b in allowed}:raise PermissionError("Branch is not permitted")
        duplicate_checks=[
                func.lower(MasterProjection.attributes["mobile"].as_string())==attrs["mobile"].lower(),
                func.lower(MasterProjection.attributes["phone"].as_string())==attrs["mobile"].lower(),
                func.lower(MasterProjection.attributes["contact"].as_string())==attrs["mobile"].lower()]
        if attrs["email"]:duplicate_checks.append(func.lower(MasterProjection.attributes["email"].as_string())==attrs["email"].lower())
        duplicate=db().scalar(select(MasterProjection.id).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER",or_(*duplicate_checks)))
        if duplicate:raise CreditValidationError("A customer with this mobile number or email already exists")
        if not attrs["customer_code"]:attrs["customer_code"]="CUS-"+uuid.uuid4().hex[:8].upper()
        row=MasterProjection(company_id=g.web_user.company_id,branch_id=branch_id,entity_type="CUSTOMER",
            global_id=str(uuid.uuid4()),name=name,attributes=attrs,is_active=True,updated_at_utc=now_utc())
        db().add(row);db().flush();audit("CUSTOMER_CREATED",row,branch_id,{"customer_code":attrs["customer_code"]})
        opening=money(values.get("opening_balance",0),"opening balance")
        if opening<0:raise CreditValidationError("Opening balance cannot be negative")
        if opening:
            opening_number=next_document_number(db(),g.web_user.company_id,branch_id,"CUSTOMER_OPENING","COP-")
            db().add(CustomerLedgerEntry(company_id=g.web_user.company_id,branch_id=branch_id,
                customer_global_id=row.global_id,entry_type="OPENING_BALANCE",display_number=opening_number,reference=opening_number,
                description="Opening Udhar balance",debit=opening,credit=0,payment_method="",notes="",
                occurred_at_utc=now_utc(),created_at_utc=now_utc(),created_by_user_id=g.web_user.id))
            audit("CUSTOMER_OPENING_BALANCE_CREATED",row,branch_id,{"amount":str(opening)})
        db().commit();return row

    @app.get("/customers",endpoint="customers_page")
    @login_required
    def customers_page_v3():
        filters=[MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER"]
        q=request.args.get("q","").strip()[:120];status=request.args.get("active","")
        if q:
            match="%"+q+"%";filters.append(or_(MasterProjection.name.ilike(match),
                MasterProjection.global_id.ilike(match),MasterProjection.attributes["mobile"].as_string().ilike(match),
                MasterProjection.attributes["phone"].as_string().ilike(match),
                MasterProjection.attributes["customer_code"].as_string().ilike(match)))
        if status=="active":filters.append(MasterProjection.is_active.is_(True))
        elif status=="archived":filters.append(MasterProjection.is_active.is_(False))
        stmt=select(MasterProjection).where(*filters).order_by(MasterProjection.name,MasterProjection.id)
        result=page_result(db(),stmt,select(func.count()).select_from(MasterProjection).where(*filters))
        balances={row.global_id:ledger_balance(db(),g.web_user.company_id,row.global_id) for row in result["rows"]}
        return render_template("customers.html",result=result,balances=balances,branches=branches(),can_write=g.web_user.role in WRITE_ROLES)

    @app.route("/customers/new",methods=["GET","POST"])
    @login_required
    def customer_create():
        writable();allowed=branches();as_json=request.accept_mimetypes.best=="application/json"
        if request.method=="GET":return render_template("customer_form.html",customer=None,branches=allowed)
        try:
            row=create_customer(request.form)
            if as_json:flash(f"Customer {row.name} added.","success");return jsonify(url=url_for("customers_page"))
            return redirect(url_for("customer_detail",row_id=row.id))
        except PermissionError as exc:db().rollback();abort(403,str(exc))
        except (CreditValidationError,ValueError) as exc:
            db().rollback()
            if as_json:return jsonify(error=str(exc)),422
            flash(str(exc),"error");return render_template("customer_form.html",customer=None,branches=allowed),422

    @app.post("/api/pos/customers",endpoint="pos_customer_create")
    @login_required
    def pos_customer_create():
        writable()
        try:
            values=request.get_json(silent=True) or {};row=create_customer(values)
            return jsonify(global_id=row.global_id,name=row.name,contact=(row.attributes or {}).get("mobile",""),
                outstanding=0,credit_limit=float(Decimal(str((row.attributes or {}).get("credit_limit",0) or 0)))),201
        except PermissionError as exc:db().rollback();abort(403,str(exc))
        except (CreditValidationError,ValueError) as exc:db().rollback();return jsonify(error=str(exc)),422

    @app.route("/customers/<int:row_id>/edit",methods=["GET","POST"])
    @login_required
    def customer_edit(row_id):
        writable();row=customer(row_id,lock=request.method=="POST");allowed=branches()
        if request.method=="GET":return render_template("customer_form.html",customer=row,branches=allowed)
        try:
            before={"name":row.name,"attributes":dict(row.attributes or {})};name,attrs=form_attributes(row.attributes)
            old_limit=str((row.attributes or {}).get("credit_limit",0));row.name=name;row.attributes=attrs;row.updated_at_utc=now_utc()
            audit("CUSTOMER_EDITED",row,details={"before":before,"after":{"name":name,"attributes":attrs}})
            if old_limit!=attrs["credit_limit"]:audit("CUSTOMER_CREDIT_LIMIT_CHANGED",row,details={"from":old_limit,"to":attrs["credit_limit"]})
            db().commit();return redirect(url_for("customer_detail",row_id=row.id))
        except CreditValidationError as exc:db().rollback();flash(str(exc),"error");return render_template("customer_form.html",customer=row,branches=allowed),422

    @app.post("/customers/<int:row_id>/toggle")
    @login_required
    def customer_toggle(row_id):
        writable();row=customer(row_id,lock=True);row.is_active=not row.is_active;row.updated_at_utc=now_utc()
        audit("CUSTOMER_REACTIVATED" if row.is_active else "CUSTOMER_ARCHIVED",row);db().commit()
        return redirect(url_for("customer_detail",row_id=row.id))

    def ledger_filters(row):
        filters=[CustomerLedgerEntry.company_id==g.web_user.company_id,
            CustomerLedgerEntry.customer_global_id==row.global_id,
            CustomerLedgerEntry.branch_id.in_(branch_ids(g.web_user))]
        branch=request.args.get("branch_id",type=int);kind=request.args.get("entry_type","").strip()[:40]
        if branch:
            if branch not in branch_ids(g.web_user):abort(403)
            filters.append(CustomerLedgerEntry.branch_id==branch)
        if kind:filters.append(CustomerLedgerEntry.entry_type==kind)
        for key,lower in (("date_from",True),("date_to",False)):
            raw=request.args.get(key,"")
            if raw:
                try:day=datetime.fromisoformat(raw).date()
                except ValueError:abort(422,"Invalid date")
                value=datetime.combine(day,time.min if lower else time.max,tzinfo=timezone.utc)
                filters.append(CustomerLedgerEntry.occurred_at_utc>=value if lower else CustomerLedgerEntry.occurred_at_utc<=value)
        return filters

    @app.get("/customers/<int:row_id>")
    @login_required
    def customer_detail(row_id):
        row=customer(row_id);filters=ledger_filters(row)
        stmt=select(CustomerLedgerEntry).where(*filters).order_by(CustomerLedgerEntry.occurred_at_utc.desc(),CustomerLedgerEntry.id.desc())
        result=page_result(db(),stmt,select(func.count()).select_from(CustomerLedgerEntry).where(*filters))
        running={}
        for entry in result["rows"]:
            debit_sum,credit_sum=db().execute(select(func.coalesce(func.sum(CustomerLedgerEntry.debit),0),
                func.coalesce(func.sum(CustomerLedgerEntry.credit),0)).where(
                CustomerLedgerEntry.company_id==g.web_user.company_id,
                CustomerLedgerEntry.customer_global_id==row.global_id,
                CustomerLedgerEntry.branch_id.in_(branch_ids(g.web_user)),
                or_(CustomerLedgerEntry.occurred_at_utc<entry.occurred_at_utc,
                    (CustomerLedgerEntry.occurred_at_utc==entry.occurred_at_utc)&(CustomerLedgerEntry.id<=entry.id)))).one()
            running[entry.id]=money(debit_sum)-money(credit_sum)
        visible=ledger_balance(db(),g.web_user.company_id,row.global_id,branch_ids(g.web_user))
        company_balance=ledger_balance(db(),g.web_user.company_id,row.global_id)
        debit,credit=db().execute(select(func.coalesce(func.sum(CustomerLedgerEntry.debit),0),func.coalesce(func.sum(CustomerLedgerEntry.credit),0)).where(
            CustomerLedgerEntry.company_id==g.web_user.company_id,CustomerLedgerEntry.customer_global_id==row.global_id)).one()
        limit=money((row.attributes or {}).get("credit_limit",0),"credit limit")
        business=dict((g.get("company_settings").business if g.get("company_settings") else {}) or {})
        business_name=business.get("legal_name") or "KAANIX";currency=business.get("currency_symbol") or "Rs"
        phone=(row.attributes or {}).get("mobile") or (row.attributes or {}).get("phone") or (row.attributes or {}).get("contact") or ""
        payment_shares={}
        for entry in result["rows"]:
            if entry.entry_type=="PAYMENT_RECEIVED":
                remaining=running[entry.id];previous=remaining+money(entry.credit)
                message=balance_whatsapp_message(business_name,"Customer",row.name,entry.display_number or entry.reference,
                    entry.occurred_at_utc,"Payment Received",entry.credit,previous,remaining,currency)
                payment_shares[entry.id]=whatsapp_handoff_url(phone,message)
        return render_template("customer_detail.html",customer=row,result=result,running=running,branches=branches(),
            outstanding=company_balance,visible_outstanding=visible,total_debit=debit,total_credit=credit,
            credit_limit=limit,available=max(Decimal("0"),limit-company_balance) if limit else None,
            payment_shares=payment_shares,can_write=g.web_user.role in WRITE_ROLES,can_reverse=g.web_user.role in ADMIN_ROLES)

    @app.post("/customers/<int:row_id>/payments")
    @login_required
    def customer_payment(row_id):
        writable();row=customer(row_id)
        try:
            entry,duplicate=post_payment(db(),g.web_user,branch_ids(g.web_user),row.global_id,request.form)
            if not duplicate:
                audit("CUSTOMER_PAYMENT_RECEIVED",row,entry.branch_id,{"amount":str(entry.credit),"reference":entry.reference})
                db().commit()
            flash("Payment already recorded." if duplicate else "Payment received.","success")
            return redirect(url_for("customer_detail",row_id=row.id))
        except PermissionError as exc:db().rollback();abort(403,str(exc))
        except CreditValidationError as exc:db().rollback();flash(str(exc),"error");return redirect(url_for("customer_detail",row_id=row.id))

    @app.post("/customers/<int:row_id>/ledger/<int:entry_id>/reverse")
    @login_required
    def customer_payment_reverse(row_id,entry_id):
        if g.web_user.role not in ADMIN_ROLES:abort(403)
        row=customer(row_id,lock=True);reason=request.form.get("reason","").strip()[:500]
        if not reason:abort(422,"Reversal reason is required")
        original=db().scalar(select(CustomerLedgerEntry).where(CustomerLedgerEntry.id==entry_id,
            CustomerLedgerEntry.company_id==g.web_user.company_id,CustomerLedgerEntry.customer_global_id==row.global_id,
            CustomerLedgerEntry.entry_type=="PAYMENT_RECEIVED").with_for_update())
        if not original:abort(404)
        if db().scalar(select(CustomerLedgerEntry.id).where(CustomerLedgerEntry.reversal_of_id==original.id)):abort(422,"Payment is already reversed")
        reversal=CustomerLedgerEntry(company_id=g.web_user.company_id,branch_id=original.branch_id,
            customer_global_id=row.global_id,entry_type="PAYMENT_REVERSAL",reference=next_document_number(
                db(),g.web_user.company_id,original.branch_id,"CUSTOMER_PAYMENT_REVERSAL","CPR-"),display_number=None,
            description="Payment reversal: "+original.reference,debit=original.credit,credit=0,
            payment_method=original.payment_method,notes=reason,occurred_at_utc=now_utc(),created_at_utc=now_utc(),
            created_by_user_id=g.web_user.id,reversal_of_id=original.id)
        db().add(reversal);audit("CUSTOMER_PAYMENT_REVERSED",row,original.branch_id,
            {"original_reference":original.reference,"reason":reason});db().commit()
        return redirect(url_for("customer_detail",row_id=row.id))

    @app.get("/customers/<int:row_id>/statement")
    @login_required
    def customer_statement(row_id):
        row=customer(row_id);filters=ledger_filters(row)
        opening=Decimal("0");raw_from=request.args.get("date_from","")
        if raw_from:
            day=datetime.fromisoformat(raw_from).date();cutoff=datetime.combine(day,time.min,tzinfo=timezone.utc)
            prior=[CustomerLedgerEntry.company_id==g.web_user.company_id,
                CustomerLedgerEntry.customer_global_id==row.global_id,
                CustomerLedgerEntry.branch_id.in_(branch_ids(g.web_user)),CustomerLedgerEntry.occurred_at_utc<cutoff]
            selected_branch=request.args.get("branch_id",type=int)
            if selected_branch:prior.append(CustomerLedgerEntry.branch_id==selected_branch)
            debit_sum,credit_sum=db().execute(select(func.coalesce(func.sum(CustomerLedgerEntry.debit),0),
                func.coalesce(func.sum(CustomerLedgerEntry.credit),0)).where(*prior)).one()
            opening=money(debit_sum)-money(credit_sum)
        entries=db().scalars(select(CustomerLedgerEntry).where(*filters).order_by(
            CustomerLedgerEntry.occurred_at_utc,CustomerLedgerEntry.id)).all()
        balance=opening;rows=[]
        for entry in entries:
            balance+=money(entry.debit)-money(entry.credit);rows.append((entry,balance))
        business=dict((g.get("company_settings").business if g.get("company_settings") else {}) or {})
        phone=(row.attributes or {}).get("mobile") or (row.attributes or {}).get("phone") or (row.attributes or {}).get("contact") or ""
        message=balance_whatsapp_message(business.get("legal_name") or "KAANIX","Customer",row.name,
            "STATEMENT",now_utc(),"Current Outstanding",balance,opening,balance,business.get("currency_symbol") or "Rs")
        return render_template("customer_statement.html",customer=row,rows=rows,opening=opening,closing=balance,
            branches=branches(),whatsapp_url=whatsapp_handoff_url(phone,message))

    @app.get("/customers/<int:row_id>/statement.csv")
    @login_required
    def customer_statement_csv(row_id):
        row=customer(row_id);entries=db().scalars(select(CustomerLedgerEntry).where(*ledger_filters(row)).order_by(
            CustomerLedgerEntry.occurred_at_utc,CustomerLedgerEntry.id)).all();out=io.StringIO();writer=csv.writer(out)
        writer.writerow(["Date","Document","Payment Reference","Description","Debit","Credit","Balance"]);balance=Decimal("0")
        for entry in entries:
            balance+=money(entry.debit)-money(entry.credit);document=entry.display_number or ("Opening balance" if entry.entry_type=="OPENING_BALANCE" else entry.reference);writer.writerow([entry.occurred_at_utc.isoformat(),document,
                entry.reference if entry.display_number and entry.reference!=entry.display_number else "",entry.description,entry.debit,entry.credit,balance])
        customer_code=str((row.attributes or {}).get("customer_code") or f"customer-{row.id}")
        return Response(out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":f'attachment; filename="{customer_code}-statement.csv"'})

    @app.get("/outstanding-credit")
    @login_required
    def outstanding_customers():
        ids=branch_ids(g.web_user)
        selected=request.args.get("branch_id",type=int)
        if selected and selected not in ids:abort(403)
        if selected:ids=[selected]
        ledger=select(CustomerLedgerEntry.customer_global_id,
            func.sum(CustomerLedgerEntry.debit-CustomerLedgerEntry.credit).label("outstanding"),
            func.max(CustomerLedgerEntry.occurred_at_utc).label("last_activity")).where(
            CustomerLedgerEntry.company_id==g.web_user.company_id,
            CustomerLedgerEntry.branch_id.in_(ids)).group_by(CustomerLedgerEntry.customer_global_id).subquery()
        filters=[MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER",ledger.c.outstanding>0]
        q=request.args.get("q","").strip()[:120]
        if q:
            match="%"+q+"%";filters.append(or_(MasterProjection.name.ilike(match),MasterProjection.attributes["mobile"].as_string().ilike(match),MasterProjection.attributes["customer_code"].as_string().ilike(match)))
        stmt=select(MasterProjection,ledger.c.outstanding,ledger.c.last_activity).join(ledger,ledger.c.customer_global_id==MasterProjection.global_id).where(*filters)
        if request.args.get("format")=="csv":
            out=io.StringIO();writer=csv.writer(out);writer.writerow(["Customer","Mobile","Credit Limit","Outstanding","Available Credit","Last Activity"])
            for customer,outstanding,last in db().execute(stmt.order_by(ledger.c.outstanding.desc())):
                attrs=customer.attributes or {};limit=money(attrs.get("credit_limit",0));values=[customer.name,attrs.get("mobile",attrs.get("contact","")),limit,outstanding,max(Decimal(0),limit-money(outstanding)) if limit else "No limit",last]
                writer.writerow(["'"+str(v) if str(v).startswith(("=","+","-","@")) else v for v in values])
            return Response("\ufeff"+out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":'attachment; filename="customer-udhar.csv"'})
        total=int(db().scalar(select(func.count()).select_from(stmt.subquery())) or 0)
        page=max(1,request.args.get("page",1,type=int));per=request.args.get("per_page",25,type=int);per=per if per in {25,50,100} else 25
        pages=max(1,(total+per-1)//per);page=min(page,pages);rows=db().execute(stmt.order_by(ledger.c.outstanding.desc(),MasterProjection.id).limit(per).offset((page-1)*per)).all()
        result={"rows":rows,"page":page,"pages":pages,"total":total,"per_page":per,"first":((page-1)*per+1 if total else 0),"last":min(page*per,total)}
        return render_template("outstanding_customers.html",result=result)
