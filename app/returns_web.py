"""Immutable, compensating Cloud sales and purchase return workflows."""
import uuid
from .document_numbers import next_document_number
from decimal import Decimal,InvalidOperation
from flask import abort,flash,g,redirect,render_template,request,url_for
from sqlalchemy import func,select
from sqlalchemy.exc import IntegrityError
from .models import (CloudDrawerMovement,CloudPaymentAllocation,CloudPosSession,CloudPurchaseDraft,CloudPurchaseDraftLine,
 CompanySettings,CustomerLedgerEntry,FinancialLine,FinancialProjection,MasterProjection,ReturnDocument,ReturnLine,
 StockMovement,VendorLedgerEntry,now_utc)
from .payment_methods import configured_refund_methods
from .connected_restaurant import OnlineFinancialRefund

ADMINS={"OWNER","ADMIN","MANAGER"}
def number(value):
 try:return Decimal(str(value or 0))
 except (InvalidOperation,TypeError,ValueError):raise ValueError("Invalid return quantity")

def register_return_routes(app,db,login_required,branch_ids):
 def returned(kind,original,line_id):
  return number(db().scalar(select(func.coalesce(func.sum(ReturnLine.quantity),0)).join(ReturnDocument,ReturnDocument.id==ReturnLine.return_id).where(ReturnDocument.company_id==g.web_user.company_id,ReturnDocument.return_type==kind,ReturnDocument.original_global_id==original,ReturnLine.original_line_id==line_id)))
 def quantities():
  ids=request.form.getlist("line_id");values=request.form.getlist("quantity");return {int(i):number(q) for i,q in zip(ids,values) if i.isdigit() and number(q)>0}
 def sale_allocations(sale):
  rows=db().scalars(select(CloudPaymentAllocation).where(CloudPaymentAllocation.company_id==g.web_user.company_id,CloudPaymentAllocation.source_type=="QUICK_SALE",CloudPaymentAllocation.source_global_id==sale.global_id).order_by(CloudPaymentAllocation.allocation_number)).all()
  if rows:return [{"method":x.method_code,"name":x.method_name,"amount":str(x.amount),"reference":x.reference} for x in rows]
  p=sale.projection or {};return [{"method":p.get("payment_method") or "UNKNOWN","name":p.get("payment_method") or "Historical payment","amount":str(sale.amount),"reference":p.get("payment_reference") or ""}]

 @app.route("/purchases/<int:row_id>/return",methods=["GET","POST"])
 @login_required
 def purchase_return(row_id):
  if g.web_user.role not in ADMINS:abort(403)
  purchase=db().scalar(select(CloudPurchaseDraft).where(CloudPurchaseDraft.id==row_id,CloudPurchaseDraft.company_id==g.web_user.company_id).with_for_update())
  if not purchase:abort(404)
  if purchase.branch_id not in branch_ids(g.web_user):abort(403)
  if purchase.status=="DRAFT":abort(422,"Only posted purchases can be returned")
  lines=db().scalars(select(CloudPurchaseDraftLine).where(CloudPurchaseDraftLine.purchase_id==purchase.id).order_by(CloudPurchaseDraftLine.id).with_for_update()).all()
  available=[]
  for line in lines:
   product=db().scalar(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.global_id==line.product_global_id));attributes=(product.attributes or {}) if product else {};line.quantity_step=str(attributes.get("quantity_step") or ("0.0001" if attributes.get("allow_fractional") else "1"))
   already=returned("PURCHASE_RETURN",purchase.global_id,line.id);stock=number(db().scalar(select(func.coalesce(func.sum(StockMovement.quantity_delta),0)).where(StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id==purchase.branch_id,StockMovement.product_global_id==line.product_global_id)));received=number(line.quantity)+number(line.foc_quantity);available.append((line,max(Decimal("0"),min(received-already,stock)),already))
  if request.method=="GET":return render_template("return_form.html",kind="Purchase",document=purchase.purchase_number,rows=available,action=url_for("purchase_return",row_id=row_id))
  try:
   key=request.form.get("idempotency_key","")[:100];existing=db().scalar(select(ReturnDocument).where(ReturnDocument.company_id==g.web_user.company_id,ReturnDocument.idempotency_key==key))
   if existing:return redirect(url_for("purchase_detail_v4",row_id=row_id))
   requested=quantities();reason=request.form.get("reason","").strip()[:1000]
   if not requested or not reason:raise ValueError("Select a quantity and provide a reason")
   limits={x.id:limit for x,limit,_ in available};chosen=[x for x in lines if x.id in requested];total=Decimal("0")
   for line in chosen:
    qty=requested[line.id]
    if qty<=0 or qty>limits[line.id]:raise ValueError("Return exceeds purchased, unreturned, or currently available stock")
    paid_remaining=max(Decimal("0"),number(line.quantity)-returned("PURCHASE_RETURN",purchase.global_id,line.id));total+=min(qty,paid_remaining)*(number(line.line_amount)/number(line.quantity))
   now=now_utc();doc=ReturnDocument(company_id=g.web_user.company_id,branch_id=purchase.branch_id,return_type="PURCHASE_RETURN",global_id=str(uuid.uuid4()),return_number=next_document_number(db(),g.web_user.company_id,purchase.branch_id,"PURCHASE_RETURN","PRET-"),original_global_id=purchase.global_id,party_global_id=purchase.vendor_global_id,reason=reason,total_amount=total,idempotency_key=key,created_by_user_id=g.web_user.id,created_at_utc=now);db().add(doc);db().flush()
   for line in chosen:
    qty=requested[line.id];paid_remaining=max(Decimal("0"),number(line.quantity)-returned("PURCHASE_RETURN",purchase.global_id,line.id));unit=number(line.line_amount)/number(line.quantity);amount=min(qty,paid_remaining)*unit;db().add(ReturnLine(return_id=doc.id,original_line_id=line.id,product_global_id=line.product_global_id,product_name=line.product_name,quantity=qty,unit_amount=unit,line_amount=amount));db().add(StockMovement(company_id=g.web_user.company_id,branch_id=purchase.branch_id,event_id=doc.global_id,product_global_id=line.product_global_id,movement_type="PURCHASE_RETURN",quantity_delta=-qty,occurred_at_utc=now,metadata_json={"original_purchase":purchase.purchase_number,"return_number":doc.return_number}))
   db().add(VendorLedgerEntry(company_id=g.web_user.company_id,branch_id=purchase.branch_id,vendor_global_id=purchase.vendor_global_id,entry_type="PURCHASE_RETURN",reference=doc.return_number,description="Return against "+purchase.purchase_number,debit=total,credit=0,payment_method="",notes=reason,occurred_at_utc=now,created_at_utc=now,created_by_user_id=g.web_user.id));db().add(FinancialProjection(company_id=g.web_user.company_id,branch_id=purchase.branch_id,entity_type="PURCHASE_RETURN",global_id=doc.global_id,status="ACTIVE",document_number=doc.return_number,amount=-total,projection={"original_global_id":purchase.global_id,"original_number":purchase.purchase_number,"vendor_global_id":purchase.vendor_global_id,"reason":reason},updated_at_utc=now));app.extensions["kaanix_admin_audit"]("PURCHASE_RETURNED","PURCHASE","RETURN",doc.return_number,{"original":purchase.purchase_number,"amount":str(total)},purchase.branch_id);db().commit();flash("Purchase return posted safely.","success");return redirect(url_for("purchase_detail_v4",row_id=row_id))
  except (ValueError,IntegrityError) as exc:db().rollback();flash(str(getattr(exc,"orig",exc)),"error");return redirect(url_for("purchase_return",row_id=row_id))

 @app.route("/sales/<int:row_id>/return",methods=["GET","POST"])
 @login_required
 def sale_return(row_id):
  if g.web_user.role not in ADMINS:abort(403)
  sale=db().scalar(select(FinancialProjection).where(FinancialProjection.id==row_id,FinancialProjection.company_id==g.web_user.company_id,FinancialProjection.entity_type=="SALE").with_for_update())
  if not sale:abort(404)
  if sale.branch_id not in branch_ids(g.web_user):abort(403)
  lines=db().scalars(select(FinancialLine).where(FinancialLine.company_id==g.web_user.company_id,FinancialLine.parent_type=="SALE",FinancialLine.parent_global_id==sale.global_id).order_by(FinancialLine.id).with_for_update()).all()
  for line in lines:line.quantity_step=str((line.data or {}).get("quantity_step") or "1")
  available=[(line,max(Decimal("0"),number(line.quantity)-returned("SALE_RETURN",sale.global_id,line.id)),returned("SALE_RETURN",sale.global_id,line.id)) for line in lines]
  original_allocations=sale_allocations(sale);sale_projection=sale.projection or {};settings=db().scalar(select(CompanySettings).where(CompanySettings.company_id==g.web_user.company_id));refund_methods=configured_refund_methods(settings.pos if settings else {})+[{'code':'CUSTOMER_CREDIT','name':'Customer Credit','reference_required':False}]
  standalone=number(db().scalar(select(func.coalesce(func.sum(OnlineFinancialRefund.amount),0)).where(OnlineFinancialRefund.company_id==g.web_user.company_id,OnlineFinancialRefund.source_type=="QUICK_SALE",OnlineFinancialRefund.source_global_id==sale.global_id,OnlineFinancialRefund.reversal_key.is_(None))));returned_value=number(db().scalar(select(func.coalesce(func.sum(ReturnDocument.total_amount),0)).where(ReturnDocument.company_id==g.web_user.company_id,ReturnDocument.return_type=="SALE_RETURN",ReturnDocument.original_global_id==sale.global_id)));remaining=max(Decimal("0"),number(sale.amount)-standalone-returned_value)
  if request.method=="GET":return render_template("return_form.html",kind="Sale",document=sale.document_number,rows=available,action=url_for("sale_return",row_id=row_id),original_allocations=original_allocations,refund_methods=refund_methods,remaining_refundable=remaining)
  try:
   key=request.form.get("idempotency_key","")[:100];existing=db().scalar(select(ReturnDocument).where(ReturnDocument.company_id==g.web_user.company_id,ReturnDocument.idempotency_key==key))
   if existing:return redirect(url_for("sale_detail",row_id=row_id))
   requested=quantities();reason=request.form.get("reason","").strip()[:1000];legacy_method=str(sale_projection.get("payment_method") or "").upper();legacy_method="CUSTOMER_CREDIT" if legacy_method=="CREDIT" else legacy_method;refund_method=str(request.form.get("refund_method") or legacy_method).strip().upper();refund_reference=str(request.form.get("refund_reference") or "").strip()[:120]
   if not requested or not reason:raise ValueError("Select a quantity and provide a reason")
   method=next((x for x in refund_methods if x["code"]==refund_method),None)
   if not method:raise ValueError("Refund method is unavailable")
   if method.get("reference_required") and not refund_reference:raise ValueError(method["name"]+" requires a reference")
   limits={x.id:limit for x,limit,_ in available};chosen=[x for x in lines if x.id in requested];total=Decimal("0")
   for line in chosen:
    if str((line.data or {}).get("inventory_mode_at_sale") or "STANDARD").upper()=="MADE_TO_ORDER":raise ValueError("Made-to-order sale lines cannot be returned. Use the approved cancellation/wastage workflow.")
    qty=requested[line.id]
    if qty<=0 or qty>limits[line.id]:raise ValueError("Return exceeds the sold quantity remaining")
    total+=qty*(number(line.amount)/number(line.quantity))
   if total>remaining:raise ValueError("Refund exceeds the remaining refundable amount")
   now=now_utc();customer_gid=sale_projection.get("customer_global_id");doc=ReturnDocument(company_id=g.web_user.company_id,branch_id=sale.branch_id,return_type="SALE_RETURN",global_id=str(uuid.uuid4()),return_number=next_document_number(db(),g.web_user.company_id,sale.branch_id,"SALE_RETURN","SRET-"),original_global_id=sale.global_id,party_global_id=customer_gid,reason=reason,total_amount=total,idempotency_key=key,created_by_user_id=g.web_user.id,created_at_utc=now);db().add(doc);db().flush()
   for line in chosen:
    qty=requested[line.id];unit=number(line.amount)/number(line.quantity);amount=qty*unit;db().add(ReturnLine(return_id=doc.id,original_line_id=line.id,product_global_id=line.product_global_id,product_name=(line.data or {}).get("product_name","Item"),quantity=qty,unit_amount=unit,line_amount=amount));db().add(StockMovement(company_id=g.web_user.company_id,branch_id=sale.branch_id,event_id=doc.global_id,product_global_id=line.product_global_id,movement_type="SALE_RETURN",quantity_delta=qty,occurred_at_utc=now,metadata_json={"original_sale":sale.document_number,"return_number":doc.return_number}))
   refund=OnlineFinancialRefund(company_id=g.web_user.company_id,branch_id=sale.branch_id,public_id=str(uuid.uuid4()),command_id=key,source_type="QUICK_SALE",source_global_id=sale.global_id,reversal_key=doc.global_id,method=refund_method,amount=total,reference=refund_reference,reason=reason,created_by_user_id=g.web_user.id,created_at_utc=now);db().add(refund);db().flush()
   if refund_method=="CASH":
    cash=db().scalar(select(CloudPosSession).where(CloudPosSession.company_id==g.web_user.company_id,CloudPosSession.branch_id==sale.branch_id,CloudPosSession.open_user_id==g.web_user.id,CloudPosSession.status=="OPEN").with_for_update())
    if not cash:raise ValueError("Cash refund requires your open POS session")
    cash.expected_cash=number(cash.expected_cash)-total;db().add(CloudDrawerMovement(company_id=g.web_user.company_id,branch_id=sale.branch_id,session_id=cash.id,public_id=str(uuid.uuid4()),source_key="REFUND:"+refund.public_id,movement_kind="SALE_REFUND",direction="OUT",amount=total,reason=reason,source_global_id=refund.public_id,recorded_by_user_id=g.web_user.id,occurred_at_utc=now))
   elif refund_method=="CUSTOMER_CREDIT":
    if not customer_gid:raise ValueError("Customer Credit refund requires a customer")
    db().add(CustomerLedgerEntry(company_id=g.web_user.company_id,branch_id=sale.branch_id,customer_global_id=customer_gid,entry_type="SALE_RETURN",reference=doc.return_number,description="Credit refund against "+sale.document_number,debit=0,credit=total,payment_method="CUSTOMER_CREDIT",notes=reason,occurred_at_utc=now,created_at_utc=now,created_by_user_id=g.web_user.id))
   db().add(FinancialProjection(company_id=g.web_user.company_id,branch_id=sale.branch_id,entity_type="SALE_RETURN",global_id=doc.global_id,status="ACTIVE",document_number=doc.return_number,amount=-total,projection={"original_global_id":sale.global_id,"original_number":sale.document_number,"customer_global_id":customer_gid,"original_payment_allocations":original_allocations,"refund_method":refund_method,"refund_reference":refund_reference,"reason":reason},updated_at_utc=now));app.extensions["kaanix_admin_audit"]("SALE_RETURNED","SALES","RETURN",doc.return_number,{"original":sale.document_number,"amount":str(total),"refund_method":refund_method},sale.branch_id);db().commit();flash("Sales return and refund posted safely.","success");return redirect(url_for("sale_detail",row_id=row_id))
  except (ValueError,IntegrityError) as exc:db().rollback();flash(str(getattr(exc,"orig",exc)),"error");return redirect(url_for("sale_return",row_id=row_id))
