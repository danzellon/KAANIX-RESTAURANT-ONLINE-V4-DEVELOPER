"""Durable, outbound-only KOT delivery for the Windows kitchen print agent."""
from datetime import timedelta
import hashlib
import json
import os
import secrets
import uuid
from zoneinfo import ZoneInfo

from flask import abort, g, jsonify, render_template, request
from sqlalchemy import select

from .models import Branch, Company, KitchenPrinter, KitchenPrintAudit, KitchenPrintJob, now_utc

PAKISTAN=ZoneInfo("Asia/Karachi")
AGENT_ENDPOINTS={"kitchen_agent_claim","kitchen_agent_ack"}

def token_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def ticket_payload(session,ticket,order,table,lines,business_name="KAANIX RESTAURANT",reprint=False):
    local=ticket.created_at_utc
    if local.tzinfo is None: local=local.replace(tzinfo=ZoneInfo("UTC"))
    local=local.astimezone(PAKISTAN)
    return {"restaurant_name":business_name,"heading":"KITCHEN ORDER TICKET","kot_number":ticket.ticket_number,
            "table":(table.code or table.name) if table else "DELIVERY","order_number":order.order_number,"date":local.strftime("%d-%m-%Y"),
            "time":local.strftime("%H:%M"),"reprint":bool(reprint),
            "lines":[{"quantity":format(line.quantity,"f").rstrip("0").rstrip("."),"item":line.product_name,"notes":line.notes or ""} for line in lines]}

def enqueue_kot(session,ticket,order,table,lines,business_name="KAANIX RESTAURANT"):
    # The owner selected manual browser printing. Keep the durable agent queue
    # isolated for possible future use, but never touch its tables unless an
    # operator explicitly enables the optional agent architecture.
    if os.environ.get("KAANIX_KITCHEN_PRINT_AGENT_ENABLED","").strip().lower() not in {"1","true","yes","on"}:return None
    if not lines:return None
    existing=session.scalar(select(KitchenPrintJob).where(KitchenPrintJob.ticket_id==ticket.id,KitchenPrintJob.is_reprint.is_(False)))
    if existing:return existing
    printer=session.scalar(select(KitchenPrinter).where(KitchenPrinter.company_id==ticket.company_id,KitchenPrinter.branch_id==ticket.branch_id,
                                                         KitchenPrinter.is_active.is_(True),KitchenPrinter.auto_print.is_(True)))
    job=KitchenPrintJob(company_id=ticket.company_id,branch_id=ticket.branch_id,printer_id=printer.id if printer else None,
        ticket_id=ticket.id,public_id=str(uuid.uuid4()),status="PENDING",job_kind="KOT",
        payload_json=json.dumps(ticket_payload(session,ticket,order,table,lines,business_name),ensure_ascii=False),
        is_reprint=False,created_at_utc=now_utc(),updated_at_utc=now_utc())
    session.add(job);session.flush()
    session.add(KitchenPrintAudit(company_id=ticket.company_id,job_id=job.id,action="QUEUED",actor="SERVER",detail="Committed with kitchen placement"))
    return job

def _bearer():
    header=request.headers.get("Authorization","")
    return header[7:].strip() if header.startswith("Bearer ") else ""

def register_kitchen_print_routes(app,db,branch_ids,login_required):
    def agent():
        raw=_bearer()
        row=db().scalar(select(KitchenPrinter).where(KitchenPrinter.token_hash==token_hash(raw),KitchenPrinter.is_active.is_(True))) if raw else None
        if not row:abort(401)
        row.last_seen_at_utc=now_utc()
        return row

    @app.get("/api/kitchen-print-agent/claim")
    def kitchen_agent_claim():
        printer=agent();now=now_utc()
        expired=db().scalars(select(KitchenPrintJob).where(KitchenPrintJob.printer_id==printer.id,KitchenPrintJob.status=="PRINTING",
                                                           KitchenPrintJob.claim_expires_at_utc<now)).all()
        for job in expired:
            job.status="UNCERTAIN";job.last_error="Agent claim expired; manual reprint decision required";job.updated_at_utc=now
            db().add(KitchenPrintAudit(company_id=printer.company_id,job_id=job.id,action="CLAIM_EXPIRED",actor=printer.name,detail=job.last_error))
        query=select(KitchenPrintJob).where(KitchenPrintJob.company_id==printer.company_id,KitchenPrintJob.branch_id==printer.branch_id,
            KitchenPrintJob.status.in_(["PENDING","REPRINT_REQUESTED"])).order_by(KitchenPrintJob.id).limit(1).with_for_update(skip_locked=True)
        if not printer.auto_print:query=query.where(KitchenPrintJob.job_kind=="TEST")
        job=db().scalar(query)
        if not job:db().commit();return ("",204)
        claim=secrets.token_urlsafe(32);job.printer_id=printer.id;job.status="PRINTING";job.claim_token_hash=token_hash(claim)
        job.claimed_at_utc=now;job.claim_expires_at_utc=now+timedelta(minutes=2);job.attempt_count+=1;job.updated_at_utc=now
        db().add(KitchenPrintAudit(company_id=printer.company_id,job_id=job.id,action="CLAIMED",actor=printer.name))
        payload=json.loads(job.payload_json);payload.update({"job_id":job.public_id,"claim_token":claim,"paper_width":printer.paper_width})
        db().commit();return jsonify(payload)

    @app.post("/api/kitchen-print-agent/jobs/<job_id>/ack")
    def kitchen_agent_ack(job_id):
        printer=agent();data=request.get_json(silent=True) or {};claim=str(data.get("claim_token", ""))
        job=db().scalar(select(KitchenPrintJob).where(KitchenPrintJob.public_id==job_id,KitchenPrintJob.company_id==printer.company_id,
                                                       KitchenPrintJob.branch_id==printer.branch_id,KitchenPrintJob.printer_id==printer.id).with_for_update())
        if not job or job.status!="PRINTING" or not claim or not secrets.compare_digest(job.claim_token_hash or "",token_hash(claim)):abort(409)
        accepted=data.get("spooler_accepted") is True;job.status="SPOOL_ACCEPTED" if accepted else "FAILED"
        job.last_error="" if accepted else str(data.get("error") or "Windows spooler rejected the job")[:1000]
        job.handed_to_spooler_at_utc=now_utc() if accepted else None;job.claim_token_hash=None;job.claim_expires_at_utc=None;job.updated_at_utc=now_utc()
        db().add(KitchenPrintAudit(company_id=printer.company_id,job_id=job.id,action=job.status,actor=printer.name,detail=job.last_error))
        db().commit();return jsonify(status=job.status,physical_print_confirmed=False)

    @app.route("/settings/kitchen-printers",methods=["GET","POST"])
    @login_required
    def kitchen_printer_settings():
        if g.web_user.role not in {"OWNER","ADMIN"}:abort(403)
        allowed=branch_ids(g.web_user);new_token=None
        if request.method=="POST":
            branch_id=int(request.form.get("branch_id",0));branch=db().get(Branch,branch_id)
            if not branch or branch.company_id!=g.web_user.company_id or branch_id not in allowed:abort(404)
            width=int(request.form.get("paper_width",80));width=width if width in {58,80} else 80
            row=db().scalar(select(KitchenPrinter).where(KitchenPrinter.company_id==g.web_user.company_id,KitchenPrinter.branch_id==branch_id))
            action=request.form.get("action","save")
            if action=="register" or not row:
                new_token=secrets.token_urlsafe(40)
                if not row:row=KitchenPrinter(company_id=g.web_user.company_id,branch_id=branch_id,name="Kitchen Printer",token_hash=token_hash(new_token));db().add(row)
                else:row.token_hash=token_hash(new_token)
            row.name=request.form.get("name","Kitchen Printer").strip()[:160] or "Kitchen Printer";row.paper_width=width
            row.auto_print=request.form.get("auto_print")=="1";row.is_active=request.form.get("is_active")=="1"
            db().commit()
        printers=db().scalars(select(KitchenPrinter).where(KitchenPrinter.company_id==g.web_user.company_id,KitchenPrinter.branch_id.in_(allowed))).all()
        jobs=db().scalars(select(KitchenPrintJob).where(KitchenPrintJob.company_id==g.web_user.company_id,KitchenPrintJob.branch_id.in_(allowed)).order_by(KitchenPrintJob.id.desc()).limit(100)).all()
        branches=db().scalars(select(Branch).where(Branch.company_id==g.web_user.company_id,Branch.id.in_(allowed),Branch.is_active.is_(True)).order_by(Branch.name)).all()
        return render_template("kitchen_printers.html",printers=printers,jobs=jobs,branches=branches,new_token=new_token)

    @app.post("/settings/kitchen-printers/test")
    @login_required
    def kitchen_printer_test():
        if g.web_user.role not in {"OWNER","ADMIN"}:abort(403)
        printer=db().get(KitchenPrinter,int(request.form.get("printer_id",0)))
        if not printer or printer.company_id!=g.web_user.company_id or printer.branch_id not in branch_ids(g.web_user):abort(404)
        payload={"restaurant_name":"KAANIX","heading":"KITCHEN PRINTER TEST","kot_number":"TEST","table":"—","order_number":"—",
                 "date":now_utc().astimezone(PAKISTAN).strftime("%d-%m-%Y"),"time":now_utc().astimezone(PAKISTAN).strftime("%H:%M"),"reprint":False,
                 "lines":[{"quantity":"1","item":"Printer connection successful","notes":"58/80mm wrapping test"}]}
        job=KitchenPrintJob(company_id=printer.company_id,branch_id=printer.branch_id,printer_id=printer.id,ticket_id=None,public_id=str(uuid.uuid4()),status="PENDING",job_kind="TEST",payload_json=json.dumps(payload),created_at_utc=now_utc(),updated_at_utc=now_utc())
        db().add(job);db().flush();db().add(KitchenPrintAudit(company_id=printer.company_id,job_id=job.id,action="TEST_QUEUED",actor=f"USER:{g.web_user.id}"));db().commit()
        return jsonify(status="queued",job_id=job.public_id),201

    @app.post("/settings/kitchen-printers/jobs/<int:job_id>/reprint")
    @login_required
    def kitchen_printer_reprint(job_id):
        if g.web_user.role not in {"OWNER","ADMIN","MANAGER"}:abort(403)
        original=db().get(KitchenPrintJob,job_id)
        if not original or original.company_id!=g.web_user.company_id or original.branch_id not in branch_ids(g.web_user) or original.job_kind!="KOT":abort(404)
        payload=json.loads(original.payload_json);payload["reprint"]=True
        job=KitchenPrintJob(company_id=original.company_id,branch_id=original.branch_id,printer_id=original.printer_id,ticket_id=original.ticket_id,
            public_id=str(uuid.uuid4()),status="REPRINT_REQUESTED",job_kind="KOT",payload_json=json.dumps(payload,ensure_ascii=False),is_reprint=True,
            reprint_of_job_id=original.id,created_at_utc=now_utc(),updated_at_utc=now_utc())
        db().add(job);db().flush();db().add(KitchenPrintAudit(company_id=job.company_id,job_id=job.id,action="REPRINT_REQUESTED",actor=f"USER:{g.web_user.id}"));db().commit()
        return jsonify(status=job.status,job_id=job.public_id),201
