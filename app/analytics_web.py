"""Bounded, tenant/branch-scoped Phase 5 business analytics and exports."""
import csv, io, math, os
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from flask import Response, abort, g, has_request_context, render_template, request, stream_with_context
from sqlalchemy import Numeric, and_, case, cast, func, literal_column, or_, select

from .models import (Branch, CloudPaymentAllocation, CloudPurchaseDraft, CloudUser, CustomerLedgerEntry, FinancialLine,
    FinancialProjection, MasterProjection, StockMovement, VendorLedgerEntry)
from .connected_restaurant import OnlineFinancialRefund
from .payment_methods import configured_refund_methods

SIZES={25,50,100}

def _display_quantity(value):
    rendered=format(Decimal(str(value or 0)),"f").rstrip("0").rstrip(".")
    return rendered or "0"

def _zone():
    configured=((g.get("company_settings").business or {}).get("timezone") if has_request_context() and g.get("company_settings") else None)
    try:return ZoneInfo(configured or os.environ.get("KAANIX_BUSINESS_TIMEZONE","Asia/Karachi"))
    except Exception:return ZoneInfo("Asia/Karachi")

def _period():
    zone=_zone();today=datetime.now(zone).date();kind=request.args.get("period","today")
    starts={"today":today,"yesterday":today-timedelta(days=1),"last7":today-timedelta(days=6),
        "week":today-timedelta(days=today.weekday()),"month":today.replace(day=1),
        "year":today.replace(month=1,day=1)}
    if kind=="last_month":
        end=today.replace(day=1)-timedelta(days=1);start=end.replace(day=1)
    elif kind=="custom":
        try:start=date.fromisoformat(request.args.get("from",""));end=date.fromisoformat(request.args.get("to",""))
        except ValueError:abort(422,"Valid custom date range required")
    else:start=starts.get(kind,today);end=today if kind not in {"yesterday"} else start
    if start>end or (end-start).days>3660:abort(422,"Invalid date range")
    begin=datetime.combine(start,time.min,zone).astimezone(timezone.utc)
    finish=datetime.combine(end+timedelta(days=1),time.min,zone).astimezone(timezone.utc)
    return {"key":kind,"today":today,"start":start,"end":end,"begin":begin,"finish":finish,
        "label":start.strftime("%d %b %Y") if start==end else f"{start:%d %b %Y} – {end:%d %b %Y}","timezone":str(zone)}

def _csv_value(value):
    text=str(value if value is not None else "")
    return "'"+text if text.startswith(("=","+","-","@")) else text

def _csv_response(name,headers,rows):
    stream=io.StringIO(newline="");writer=csv.writer(stream);writer.writerow(headers)
    for row in rows:writer.writerow([_csv_value(value) for value in row])
    response=Response("\ufeff"+stream.getvalue(),mimetype="text/csv")
    response.headers["Content-Disposition"]=f'attachment; filename="{name}.csv"';return response

def _stream_csv(name,headers,rows):
    def generate():
        out=io.StringIO(newline="");writer=csv.writer(out);writer.writerow(headers);yield "\ufeff"+out.getvalue()
        for row in rows:
            out.seek(0);out.truncate(0);writer.writerow([_csv_value(value) for value in row]);yield out.getvalue()
    response=Response(stream_with_context(generate()),mimetype="text/csv")
    response.headers["Content-Disposition"]=f'attachment; filename="{name}.csv"';return response

def register_analytics_routes(app,db,branch_ids,login_required):
    def branches():
        ids=branch_ids(g.web_user);return db().scalars(select(Branch).where(Branch.company_id==g.web_user.company_id,Branch.id.in_(ids)).order_by(Branch.name)).all()
    def scope(model,period=None):
        ids=branch_ids(g.web_user);chosen=request.args.get("branch_id",type=int)
        if chosen and chosen not in ids:abort(403)
        filters=[model.company_id==g.web_user.company_id,model.branch_id.in_([chosen] if chosen else ids)]
        if period:filters += [model.updated_at_utc>=period["begin"],model.updated_at_utc<period["finish"]]
        return filters,chosen
    def paging(total):
        size=request.args.get("per_page",25,type=int);size=size if size in SIZES else 25
        pages=max(1,math.ceil(total/size));page=min(max(1,request.args.get("page",1,type=int)),pages)
        return {"page":page,"pages":pages,"per_page":size,"total":total,"first":((page-1)*size+1 if total else 0),"last":min(page*size,total),"rows":[]}
    def render(title,kind,result,period,summary=None,columns=None,rows=None,note=""):
        result["rows"]=rows or []
        return render_template("analytics_report.html",title=title,kind=kind,result=result,period=period,
            summary=summary or {},columns=columns or [],branches=branches(),selected_branch=request.args.get("branch_id",type=int),note=note)
    def line_cost_expr():
        stored=cast(FinancialLine.data["cost_amount"].as_string(),Numeric(18,2))
        unit=cast(FinancialLine.data["historical_unit_cost"].as_string(),Numeric(18,2))*FinancialLine.quantity
        legacy=cast(FinancialLine.data["purchase_rate"].as_string(),Numeric(18,2))*FinancialLine.quantity
        return func.coalesce(stored,unit,legacy)
    def sale_costs():
        cost=line_cost_expr()
        return select(FinancialLine.parent_global_id.label("gid"),func.sum(cost).label("cost"),
            func.sum(case((cost.is_(None),1),else_=0)).label("missing")).where(
            FinancialLine.company_id==g.web_user.company_id,FinancialLine.parent_type=="SALE").group_by(FinancialLine.parent_global_id).subquery()
    def payment_name(code):
        normalized=str(code or "UNKNOWN").upper()
        if normalized in {"CREDIT","CUSTOMER_CREDIT"}:return "Customer Credit"
        settings=g.get("company_settings");names={x["code"]:x["name"] for x in configured_refund_methods(settings.pos if settings else {})};return names.get(normalized,normalized)
    def refund_filters(period):
        ids=branch_ids(g.web_user);chosen=request.args.get("branch_id",type=int)
        if chosen and chosen not in ids:abort(403)
        return [OnlineFinancialRefund.company_id==g.web_user.company_id,OnlineFinancialRefund.branch_id.in_([chosen] if chosen else ids),OnlineFinancialRefund.created_at_utc>=period["begin"],OnlineFinancialRefund.created_at_utc<period["finish"]]

    def dashboard_context():
        p=_period();filters,_=scope(FinancialProjection,p);sales=filters+[FinancialProjection.entity_type=="SALE"]
        costs=sale_costs();revenue=func.coalesce(func.sum(FinancialProjection.amount),0)
        cogs=func.coalesce(func.sum(costs.c.cost),0);count=func.count(FinancialProjection.id)
        totals=db().execute(select(revenue,count,cogs,func.coalesce(func.sum(costs.c.missing),0)).select_from(FinancialProjection).outerjoin(
            costs,costs.c.gid==FinancialProjection.global_id).where(*sales)).one()
        expenses=db().scalar(select(func.coalesce(func.sum(FinancialProjection.amount),0)).where(*filters,FinancialProjection.entity_type=="EXPENSE")) or 0
        purchases=db().scalar(select(func.coalesce(func.sum(FinancialProjection.amount),0)).where(*filters,FinancialProjection.entity_type=="PURCHASE")) or 0
        ids=branch_ids(g.web_user);chosen=request.args.get("branch_id",type=int)
        if chosen and chosen not in ids:abort(403)
        selected=[chosen] if chosen else ids
        credit=db().scalar(select(func.coalesce(func.sum(CustomerLedgerEntry.debit-CustomerLedgerEntry.credit),0)).where(CustomerLedgerEntry.company_id==g.web_user.company_id,CustomerLedgerEntry.branch_id.in_(selected))) or 0
        payable=db().scalar(select(func.coalesce(func.sum(VendorLedgerEntry.credit-VendorLedgerEntry.debit),0)).where(VendorLedgerEntry.company_id==g.web_user.company_id,VendorLedgerEntry.branch_id.in_(selected))) or 0
        stock=select(StockMovement.product_global_id,func.sum(StockMovement.quantity_delta).label("qty")).where(StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id.in_(selected)).group_by(StockMovement.product_global_id).subquery()
        qty=func.coalesce(stock.c.qty,0);current_cost=func.coalesce(cast(MasterProjection.attributes["purchase_price"].as_string(),Numeric(18,2)),0);selling=func.coalesce(cast(MasterProjection.attributes["selling_price"].as_string(),Numeric(18,2)),0);low_level=func.coalesce(cast(MasterProjection.attributes["low_stock_level"].as_string(),Numeric(18,4)),0)
        inv_cost,inv_retail,low,out=db().execute(select(func.coalesce(func.sum(qty*current_cost),0),func.coalesce(func.sum(qty*selling),0),func.coalesce(func.sum(case((and_(qty>0,qty<=low_level),1),else_=0)),0),func.coalesce(func.sum(case((qty<=0,1),else_=0)),0)).select_from(MasterProjection).outerjoin(stock,stock.c.product_global_id==MasterProjection.global_id).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.is_active.is_(True))).one()
        metric={"today_sales":totals[0],"gross_profit":Decimal(str(totals[0]))-Decimal(str(totals[2])),"expenses":expenses,
            "net_result":Decimal(str(totals[0]))-Decimal(str(totals[2]))-Decimal(str(expenses)),"purchases":purchases,"sale_count":totals[1],
            "average_sale":Decimal(str(totals[0]))/totals[1] if totals[1] else 0,"missing_cost_lines":totals[3],
            "outstanding_credit":credit,"outstanding_payables":payable,"inventory_cost":inv_cost,"inventory_retail":inv_retail,"low_stock":low,"out_stock":out}
        day=func.date(FinancialProjection.updated_at_utc)
        trend=db().execute(select(day.label("day"),func.sum(FinancialProjection.amount)).where(*sales).group_by(day).order_by(day).limit(370)).all()
        sale_rows=db().scalars(select(FinancialProjection).where(*sales)).all();sale_gids=[x.global_id for x in sale_rows];allocation_rows=db().scalars(select(CloudPaymentAllocation).where(CloudPaymentAllocation.company_id==g.web_user.company_id,CloudPaymentAllocation.source_global_id.in_(sale_gids or [""]))).all();allocated_sources={x.source_global_id for x in allocation_rows};payment_totals={}
        for allocation in allocation_rows:
            name=payment_name(allocation.method_code);payment_totals[name]=payment_totals.get(name,Decimal(0))+Decimal(str(allocation.amount))
        for sale in sale_rows:
            if sale.global_id not in allocated_sources:
                name=payment_name((sale.projection or {}).get("payment_method"));payment_totals[name]=payment_totals.get(name,Decimal(0))+Decimal(str(sale.amount))
        for method,amount in db().execute(select(OnlineFinancialRefund.method,func.sum(OnlineFinancialRefund.amount)).where(*refund_filters(p)).group_by(OnlineFinancialRefund.method)):
            name=payment_name(method);payment_totals[name]=payment_totals.get(name,Decimal(0))-Decimal(str(amount or 0))
        payments=sorted(payment_totals.items(),key=lambda x:x[1],reverse=True)
        recent=db().scalars(select(FinancialProjection).where(*sales).order_by(FinancialProjection.updated_at_utc.desc()).limit(6)).all()
        return {"metrics":metric,"period":p,"branches":branches(),"selected_branch":chosen,"trend":[[str(x),float(y)] for x,y in trend],"payments":[[x or "UNKNOWN",float(y)] for x,y in payments],"recent_sales":recent}

    app.extensions["kaanix_dashboard_context"]=dashboard_context

    @app.get("/reports")
    @login_required
    def reports_index():return render_template("reports_index.html")

    @app.get("/reports/sales")
    @login_required
    def sales_report():
        p=_period();filters,_=scope(FinancialProjection,p);filters.append(FinancialProjection.entity_type=="SALE")
        q=request.args.get("q","").strip()[:120];payment=request.args.get("payment","")[:30]
        if payment:
            codes=["CREDIT","CUSTOMER_CREDIT"] if payment in {"CREDIT","CUSTOMER_CREDIT"} else [payment]
            allocated=select(CloudPaymentAllocation.source_global_id).where(CloudPaymentAllocation.company_id==g.web_user.company_id,CloudPaymentAllocation.branch_id.in_(branch_ids(g.web_user)),CloudPaymentAllocation.method_code.in_(codes))
            filters.append(or_(FinancialProjection.global_id.in_(allocated),FinancialProjection.projection["payment_method"].as_string().in_(codes)))
        if q:
            m="%"+q+"%";matching_sales=select(FinancialLine.parent_global_id).where(FinancialLine.company_id==g.web_user.company_id,FinancialLine.parent_type=="SALE",or_(FinancialLine.data["product_name"].as_string().ilike(m),FinancialLine.data["barcode"].as_string().ilike(m)))
            filters.append(or_(FinancialProjection.document_number.ilike(m),FinancialProjection.global_id.ilike(m),FinancialProjection.projection["customer_name"].as_string().ilike(m),FinancialProjection.projection["payment_method"].as_string().ilike(m),FinancialProjection.global_id.in_(matching_sales)))
        costs=sale_costs();base=select(FinancialProjection,costs.c.cost,costs.c.missing).outerjoin(costs,costs.c.gid==FinancialProjection.global_id).where(*filters)
        total=int(db().scalar(select(func.count()).select_from(FinancialProjection).where(*filters)) or 0);result=paging(total)
        all_rows=db().execute(base.order_by(FinancialProjection.updated_at_utc.desc(),FinancialProjection.id.desc()).limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all()
        rows=[];branch_names={branch.id:branch.name for branch in branches()};page_gids=[x[0].global_id for x in all_rows];alloc_rows=db().scalars(select(CloudPaymentAllocation).where(CloudPaymentAllocation.company_id==g.web_user.company_id,CloudPaymentAllocation.source_global_id.in_(page_gids or [""])).order_by(CloudPaymentAllocation.allocation_number)).all();alloc_map={};[alloc_map.setdefault(x.source_global_id,[]).append(x) for x in alloc_rows];refund_rows=db().execute(select(OnlineFinancialRefund.source_global_id,func.sum(OnlineFinancialRefund.amount)).where(OnlineFinancialRefund.company_id==g.web_user.company_id,OnlineFinancialRefund.source_global_id.in_(page_gids or [""])).group_by(OnlineFinancialRefund.source_global_id)).all();refund_map={x:Decimal(str(y or 0)) for x,y in refund_rows}
        for sale,cost,missing in all_rows:
            proj=sale.projection or {};net=Decimal(str(sale.amount));c=Decimal(str(cost or 0));payments=alloc_map.get(sale.global_id);payment_text=" + ".join(f"{payment_name(x.method_code)} {Decimal(str(x.amount)):.2f}" for x in payments) if payments else payment_name(proj.get("payment_method"));refunded=refund_map.get(sale.global_id,Decimal(0));rows.append([sale.updated_at_utc.strftime("%d-%m-%Y"),sale.document_number,proj.get("customer_name","Walk-in"),branch_names.get(sale.branch_id,"—"),payment_text,proj.get("subtotal",sale.amount),proj.get("discount_amount",0),sale.amount,refunded,net-refunded,c,(net-refunded)-c,proj.get("created_by_cloud_user","—"),sale.id,missing or 0])
        if request.args.get("format")=="csv":
            company_id=g.web_user.company_id
            def data():
                with app.extensions["kaanix_sessions"]() as export_db:
                    for sale,cost,missing in export_db.execute(base.order_by(FinancialProjection.updated_at_utc.desc()).execution_options(yield_per=1000)):
                        x=sale.projection or {};items=export_db.scalars(select(CloudPaymentAllocation).where(CloudPaymentAllocation.company_id==company_id,CloudPaymentAllocation.source_global_id==sale.global_id).order_by(CloudPaymentAllocation.allocation_number)).all();payment_text=" + ".join(f"{payment_name(item.method_code)} {Decimal(str(item.amount)):.2f}" for item in items) if items else payment_name(x.get("payment_method"));refunded=export_db.scalar(select(func.coalesce(func.sum(OnlineFinancialRefund.amount),0)).where(OnlineFinancialRefund.company_id==company_id,OnlineFinancialRefund.source_global_id==sale.global_id)) or 0;yield [sale.updated_at_utc.strftime("%d-%m-%Y"),sale.document_number,x.get("customer_name"),payment_text,x.get("subtotal",sale.amount),x.get("discount_amount",0),sale.amount,refunded,Decimal(str(sale.amount))-Decimal(str(refunded)),cost if not missing else "COST UNAVAILABLE"]
            return _stream_csv("sales-report",["Date","Invoice","Customer","Payment Allocations","Gross","Discount","Payable","Refunds","Net After Refunds","Historical COGS"],data())
        summary=db().execute(select(func.coalesce(func.sum(FinancialProjection.amount),0),func.count()).where(*filters)).one();refund_total=db().scalar(select(func.coalesce(func.sum(OnlineFinancialRefund.amount),0)).where(*refund_filters(p))) or 0;gross=Decimal(str(summary[0]));refund_total=Decimal(str(refund_total))
        return render("Sales Report","sales",result,p,{"Gross sales":gross,"Refunds":refund_total,"Net sales":gross-refund_total,"Transactions":summary[1]},["Date","Invoice","Customer","Branch","Payment","Gross","Discount","Payable","Refunds","Net after refunds","COGS","Gross Profit","User"],rows,"Revenue is counted once per sale. Payment allocations are displayed separately and never multiply revenue.")

    @app.get("/reports/profit")
    @login_required
    def profit_report():
        p=_period();filters,_=scope(FinancialProjection,p);costs=sale_costs();sales=filters+[FinancialProjection.entity_type=="SALE"]
        gross=cast(FinancialProjection.projection["subtotal"].as_string(),Numeric(18,2));discount=cast(FinancialProjection.projection["discount_amount"].as_string(),Numeric(18,2))
        values=db().execute(select(func.coalesce(func.sum(gross),func.sum(FinancialProjection.amount),0),func.coalesce(func.sum(discount),0),func.coalesce(func.sum(FinancialProjection.amount),0),func.coalesce(func.sum(costs.c.cost),0),func.coalesce(func.sum(costs.c.missing),0)).select_from(FinancialProjection).outerjoin(costs,costs.c.gid==FinancialProjection.global_id).where(*sales)).one()
        expenses=db().scalar(select(func.coalesce(func.sum(FinancialProjection.amount),0)).where(*filters,FinancialProjection.entity_type=="EXPENSE")) or 0
        net=Decimal(str(values[2]));cogs=Decimal(str(values[3]));profit=net-cogs;margin=(profit/net*100 if net else 0)
        summary={"Gross sales":values[0],"Discounts":values[1],"Net sales":net,"COGS":cogs,"Gross profit":profit,"Expenses":expenses,"Net operating result":profit-Decimal(str(expenses)),"Gross margin %":f"{margin:.2f}%"}
        result=paging(0);return render("Profit Analysis","profit",result,p,summary,[],[],f"{values[4]} line(s) lack historical cost and are excluded from COGS.")

    @app.get("/reports/top-items")
    @login_required
    def top_items_report():
        p=_period();filters,_=scope(FinancialProjection,p);filters.append(FinancialProjection.entity_type=="SALE");cost=line_cost_expr()
        q=request.args.get("q","").strip()[:120];line_filters=[]
        if q:
            match="%"+q+"%";line_filters.append(or_(FinancialLine.data["product_name"].as_string().ilike(match),FinancialLine.data["barcode"].as_string().ilike(match)))
        product_name=literal_column("financial_lines.data ->> 'product_name'")
        stmt=select(FinancialLine.product_global_id,product_name.label("name"),func.sum(FinancialLine.quantity).label("qty"),func.sum(FinancialLine.amount).label("sales"),func.sum(cost).label("cost")).join(FinancialProjection,and_(FinancialProjection.global_id==FinancialLine.parent_global_id,FinancialProjection.company_id==FinancialLine.company_id)).where(FinancialLine.parent_type=="SALE",*filters).group_by(FinancialLine.product_global_id,product_name)
        if line_filters:stmt=stmt.where(*line_filters)
        ranking=request.args.get("rank","quantity");order={"revenue":func.sum(FinancialLine.amount),"profit":func.sum(FinancialLine.amount)-func.coalesce(func.sum(cost),0)}.get(ranking,func.sum(FinancialLine.quantity))
        total=int(db().scalar(select(func.count()).select_from(stmt.subquery())) or 0);result=paging(total);raw=db().execute(stmt.order_by(order.desc()).limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all()
        products={x.global_id:x for x in db().scalars(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.global_id.in_([x[0] for x in raw]))).all()}
        rows=[]
        for gid,name,qty,sales,cogs in raw:
            item=products.get(gid);a=item.attributes if item else {};profit=Decimal(str(sales or 0))-Decimal(str(cogs or 0));rows.append([name or (item.name if item else gid),a.get("barcode",""),a.get("category",""),_display_quantity(qty),sales,cogs if cogs is not None else "Unavailable",profit if cogs is not None else "Unavailable",f"{profit/Decimal(str(sales))*100:.2f}%" if sales and cogs is not None else "—"])
        return render("Top Selling Items","items",result,p,{},["Product","Barcode","Category","Quantity","Net Sales","COGS","Gross Profit","Margin"],rows)

    @app.get("/reports/payments")
    @login_required
    def payment_report():
        p=_period();filters,_=scope(FinancialProjection,p);filters.append(FinancialProjection.entity_type=="SALE");sales=db().scalars(select(FinancialProjection).where(*filters)).all();gids=[x.global_id for x in sales];allocation_rows=db().scalars(select(CloudPaymentAllocation).where(CloudPaymentAllocation.company_id==g.web_user.company_id,CloudPaymentAllocation.source_global_id.in_(gids or [""]))).all();by_sale={};[by_sale.setdefault(x.source_global_id,[]).append(x) for x in allocation_rows];totals={};transactions={}
        for sale in sales:
            allocations=by_sale.get(sale.global_id)
            if allocations:
                for item in allocations:
                    method=payment_name(item.method_code);totals[method]=totals.get(method,Decimal(0))+Decimal(str(item.amount));transactions.setdefault(method,set()).add(sale.global_id)
            else:
                method=payment_name((sale.projection or {}).get("payment_method"));totals[method]=totals.get(method,Decimal(0))+Decimal(str(sale.amount));transactions.setdefault(method,set()).add(sale.global_id)
        refunds={}
        for method,amount in db().execute(select(OnlineFinancialRefund.method,func.sum(OnlineFinancialRefund.amount)).where(*refund_filters(p)).group_by(OnlineFinancialRefund.method)):
            name=payment_name(method);refunds[name]=refunds.get(name,Decimal(0))+Decimal(str(amount or 0))
        methods=sorted(set(totals)|set(refunds),key=lambda x:(-(totals.get(x,Decimal(0))-refunds.get(x,Decimal(0))),x));rows=[[method,len(transactions.get(method,set())),totals.get(method,Decimal(0)),refunds.get(method,Decimal(0)),totals.get(method,Decimal(0))-refunds.get(method,Decimal(0))] for method in methods];gross=sum((Decimal(str(x.amount)) for x in sales),Decimal(0));refund_total=sum(refunds.values(),Decimal(0));collected=sum((totals.get(x,Decimal(0))-refunds.get(x,Decimal(0)) for x in methods if x!="Customer Credit"),Decimal(0));ids=branch_ids(g.web_user);chosen=request.args.get("branch_id",type=int);receivable=db().scalar(select(func.coalesce(func.sum(CustomerLedgerEntry.debit-CustomerLedgerEntry.credit),0)).where(CustomerLedgerEntry.company_id==g.web_user.company_id,CustomerLedgerEntry.branch_id.in_([chosen] if chosen else ids))) or 0;result=paging(len(rows));result.update(first=1 if rows else 0,last=len(rows),rows=rows)
        return render("Payment Method Analysis","payments",result,p,{"Gross sales":gross,"Refunds":refund_total,"Net sales":gross-refund_total,"Total collected":collected,"Customer Credit receivable":receivable,"Transactions":len(sales)},["Payment Method","Sales","Gross allocated","Refunded","Net collected / receivable"],rows,"Customer Credit is a receivable, not physical cash. Refunds are grouped by the actual refund method.")

    @app.get("/reports/top-customers")
    @login_required
    def top_customers_report():
        p=_period();filters,_=scope(FinancialProjection,p);filters.append(FinancialProjection.entity_type=="SALE")
        customer_id=literal_column("financial_entities.projection ->> 'customer_global_id'")
        sales=select(customer_id.label("gid"),func.count().label("purchases"),func.sum(FinancialProjection.amount).label("sales")).where(*filters,customer_id.isnot(None)).group_by(customer_id).subquery()
        balances=select(CustomerLedgerEntry.customer_global_id.label("gid"),func.sum(CustomerLedgerEntry.debit-CustomerLedgerEntry.credit).label("balance")).where(CustomerLedgerEntry.company_id==g.web_user.company_id,CustomerLedgerEntry.branch_id.in_(branch_ids(g.web_user))).group_by(CustomerLedgerEntry.customer_global_id).subquery()
        stmt=select(MasterProjection,sales.c.purchases,sales.c.sales,func.coalesce(balances.c.balance,0)).join(sales,sales.c.gid==MasterProjection.global_id).outerjoin(balances,balances.c.gid==MasterProjection.global_id).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER")
        rank=request.args.get("rank","sales");order={"purchases":sales.c.purchases,"outstanding":func.coalesce(balances.c.balance,0)}.get(rank,sales.c.sales)
        total=int(db().scalar(select(func.count()).select_from(stmt.subquery())) or 0);result=paging(total);raw=db().execute(stmt.order_by(order.desc()).limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all()
        rows=[[x.name,(x.attributes or {}).get("mobile",(x.attributes or {}).get("contact","")),count,amount,Decimal(str(amount))/count if count else 0,balance] for x,count,amount,balance in raw]
        return render("Top Customers","customers",result,p,{},["Customer","Mobile","Purchases","Total Sales","Average Sale","Current Udhar"],rows)

    @app.get("/reports/customer-udhar")
    @login_required
    def customer_udhar_report():
        from flask import redirect, url_for
        return redirect(url_for("outstanding_customers",**request.args))

    @app.get("/reports/vendor-payables")
    @login_required
    def vendor_payables_report():
        from flask import redirect, url_for
        return redirect(url_for("outstanding_vendors",**request.args))

    @app.get("/reports/expenses")
    @login_required
    def expense_report():
        p=_period();filters,_=scope(FinancialProjection,p);filters.append(FinancialProjection.entity_type=="EXPENSE");q=request.args.get("q","").strip()[:120]
        if q:
            m="%"+q+"%";filters.append(or_(FinancialProjection.document_number.ilike(m),FinancialProjection.projection["category"].as_string().ilike(m),FinancialProjection.projection["description"].as_string().ilike(m),FinancialProjection.projection["payment_method"].as_string().ilike(m)))
        stmt=select(FinancialProjection).where(*filters).order_by(FinancialProjection.updated_at_utc.desc());total=int(db().scalar(select(func.count()).select_from(FinancialProjection).where(*filters)) or 0);result=paging(total)
        selected=db().scalars(stmt.limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all();rows=[[x.updated_at_utc,(x.projection or {}).get("category","—"),(x.projection or {}).get("description",x.document_number),(x.projection or {}).get("payment_method","—"),x.amount,(x.projection or {}).get("created_by_cloud_user","—")] for x in selected]
        if request.args.get("format")=="csv":
            def data():
                with app.extensions["kaanix_sessions"]() as export_db:
                    for x in export_db.scalars(stmt.execution_options(yield_per=1000)):yield [x.updated_at_utc,(x.projection or {}).get("category"),(x.projection or {}).get("description",x.document_number),(x.projection or {}).get("payment_method"),x.amount,(x.projection or {}).get("created_by_cloud_user")]
            return _stream_csv("expense-report",["Date","Category","Description","Payment","Amount","User"],data())
        amount=db().scalar(select(func.coalesce(func.sum(FinancialProjection.amount),0)).where(*filters));return render("Expense Report","expenses",result,p,{"Total expenses":amount},["Date","Category","Description / Reference","Payment","Amount","User"],rows)

    @app.get("/reports/purchases")
    @login_required
    def purchase_report():
        p=_period();filters,_=scope(FinancialProjection,p);filters.append(FinancialProjection.entity_type=="PURCHASE");q=request.args.get("q","").strip()[:120];status=request.args.get("status","")[:30];payment=request.args.get("payment","")[:30]
        if status:filters.append(FinancialProjection.status==status)
        if payment:filters.append(FinancialProjection.projection["payment_method"].as_string()==payment)
        if q:
            m="%"+q+"%";matching=select(FinancialLine.parent_global_id).where(FinancialLine.company_id==g.web_user.company_id,FinancialLine.parent_type=="PURCHASE",or_(FinancialLine.data["product_name"].as_string().ilike(m),FinancialLine.data["barcode"].as_string().ilike(m)))
            filters.append(or_(FinancialProjection.document_number.ilike(m),FinancialProjection.global_id.ilike(m),FinancialProjection.projection["vendor_name"].as_string().ilike(m),FinancialProjection.projection["supplier_reference"].as_string().ilike(m),FinancialProjection.global_id.in_(matching)))
        stmt=select(FinancialProjection).where(*filters).order_by(FinancialProjection.updated_at_utc.desc());total=int(db().scalar(select(func.count()).select_from(FinancialProjection).where(*filters)) or 0);result=paging(total);selected=db().scalars(stmt.limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all();rows=[]
        for x in selected:
            a=x.projection or {};rows.append([x.updated_at_utc,x.document_number,a.get("vendor_name","—"),x.status,a.get("subtotal",x.amount),a.get("discount",0),x.amount,a.get("amount_paid",0),a.get("amount_payable",Decimal(str(x.amount))-Decimal(str(a.get("amount_paid",0) or 0))),a.get("payment_method","—")])
        if request.args.get("format")=="csv":
            def data():
                with app.extensions["kaanix_sessions"]() as export_db:
                    for x in export_db.scalars(stmt.execution_options(yield_per=1000)):yield [x.updated_at_utc,x.document_number,(x.projection or {}).get("vendor_name"),x.status,(x.projection or {}).get("subtotal",x.amount),(x.projection or {}).get("discount",0),x.amount,(x.projection or {}).get("amount_paid",0),(x.projection or {}).get("amount_payable",0),(x.projection or {}).get("payment_method")]
            return _stream_csv("purchase-report",["Date","Purchase","Vendor","Status","Gross","Discount","Grand Total","Paid","Outstanding","Payment"],data())
        grand=db().scalar(select(func.coalesce(func.sum(FinancialProjection.amount),0)).where(*filters));return render("Purchase Report","purchases",result,p,{"Grand total":grand,"Purchases":total},["Date","Purchase","Vendor","Status","Gross","Discount","Grand Total","Paid","Outstanding","Payment"],rows)

    @app.get("/reports/stock")
    @login_required
    def stock_report():
        ids=branch_ids(g.web_user);chosen=request.args.get("branch_id",type=int)
        if chosen and chosen not in ids:abort(403)
        allowed=[chosen] if chosen else ids;q=request.args.get("q","").strip()[:120];status=request.args.get("status","current")
        totals=select(StockMovement.product_global_id,func.sum(StockMovement.quantity_delta).label("qty")).where(StockMovement.company_id==g.web_user.company_id,StockMovement.branch_id.in_(allowed)).group_by(StockMovement.product_global_id).subquery()
        filters=[MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="PRODUCT",MasterProjection.is_active.is_(True)]
        if q:
            m="%"+q+"%";filters.append(or_(MasterProjection.name.ilike(m),MasterProjection.attributes["barcode"].as_string().ilike(m)))
        qty=func.coalesce(totals.c.qty,0);low=cast(MasterProjection.attributes["low_stock_level"].as_string(),Numeric(18,4))
        if status=="out":filters.append(qty<=0)
        elif status=="low":filters.extend([qty>0,qty<=func.coalesce(low,0)])
        stmt=select(MasterProjection,qty).outerjoin(totals,totals.c.product_global_id==MasterProjection.global_id).where(*filters).order_by(MasterProjection.name)
        total=int(db().scalar(select(func.count()).select_from(stmt.subquery())) or 0);result=paging(total);raw=db().execute(stmt.limit(result["per_page"]).offset((result["page"]-1)*result["per_page"])).all();rows=[]
        for product,quantity in raw:
            a=product.attributes or {};cost=Decimal(str(a.get("purchase_price",0) or 0));sell=Decimal(str(a.get("selling_price",0) or 0));value=Decimal(str(quantity or 0));rows.append([product.name,a.get("barcode",""),a.get("category",""),_display_quantity(quantity),cost,value*cost,sell,value*sell])
        return render("Stock Valuation","stock",result,_period(),{},["Product","Barcode","Category","Quantity","Current Cost","Cost Value","Selling Price","Retail Value"],rows,"Valuation uses current purchase cost; it is not FIFO or weighted-average accounting.")

    return dashboard_context
