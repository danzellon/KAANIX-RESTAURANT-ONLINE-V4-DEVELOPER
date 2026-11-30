"""Connected PostgreSQL POS-session and physical drawer custody workflows."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import uuid

from flask import abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .models import Branch, CloudDrawerMovement, CloudPosSession, now_utc
from .document_numbers import next_document_number

MONEY = Decimal("0.01")
ROLES = {"OWNER", "ADMIN", "MANAGER"}


def _money(value, label, positive=False):
    try:
        amount = Decimal(str(value)).quantize(MONEY, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Invalid {label}")
    if not amount.is_finite() or amount < 0 or (positive and amount <= 0):
        raise ValueError(f"Invalid {label}")
    return amount


def register_pos_session_routes(app, db, branch_ids, login_required):
    def active(lock=False):
        statement = select(CloudPosSession).where(
            CloudPosSession.company_id == g.web_user.company_id,
            CloudPosSession.open_user_id == g.web_user.id,
            CloudPosSession.status == "OPEN")
        return db().scalar(statement.with_for_update() if lock else statement)

    @app.route("/pos-session", methods=["GET", "POST"])
    @login_required
    def pos_session_page():
        if g.web_user.role not in ROLES and g.web_user.permission_preset != "CASHIER": abort(403)
        if request.method == "POST":
            action = str(request.form.get("action") or "").lower()
            try:
                if action == "open":
                    key = str(request.form.get("command_id") or "").strip()
                    try: public_id = str(uuid.UUID(key))
                    except (ValueError, AttributeError): raise ValueError("Valid command identity required")
                    existing = db().scalar(select(CloudPosSession).where(
                        CloudPosSession.company_id == g.web_user.company_id,
                        CloudPosSession.public_id == public_id))
                    if existing: return redirect(url_for("pos_session_page"))
                    if active(lock=True): raise ValueError("You already have an open POS session")
                    branch_id = int(request.form.get("branch_id") or 0)
                    if branch_id not in branch_ids(g.web_user): raise PermissionError("Branch is not permitted")
                    opening = _money(request.form.get("opening_cash", 0), "opening cash")
                    db().add(CloudPosSession(company_id=g.web_user.company_id, branch_id=branch_id,
                        user_id=g.web_user.id, open_user_id=g.web_user.id, public_id=public_id,
                        display_number=next_document_number(db(),g.web_user.company_id,branch_id,"POS_SESSION","POS-"),
                        status="OPEN", opening_cash=opening, expected_cash=opening,
                        opened_at_utc=now_utc()))
                    db().commit(); flash("POS session opened. Cash custody is now active.", "success")
                elif action in {"cash_in", "cash_out"}:
                    row = active(lock=True)
                    if not row: raise ValueError("Open your POS session first")
                    key = str(request.form.get("command_id") or "").strip()
                    try: public_id = str(uuid.UUID(key))
                    except (ValueError, AttributeError): raise ValueError("Valid command identity required")
                    source_key = "MANUAL:" + public_id
                    existing = db().scalar(select(CloudDrawerMovement).where(
                        CloudDrawerMovement.company_id == g.web_user.company_id,
                        CloudDrawerMovement.source_key == source_key))
                    if existing: return redirect(url_for("pos_session_page"))
                    amount = _money(request.form.get("amount"), "amount", positive=True)
                    reason = str(request.form.get("reason") or "").strip()[:1000]
                    if not reason: raise ValueError("Reason is required")
                    direction = "IN" if action == "cash_in" else "OUT"
                    row.expected_cash = Decimal(str(row.expected_cash)) + (amount if direction == "IN" else -amount)
                    db().add(CloudDrawerMovement(company_id=g.web_user.company_id,
                        branch_id=row.branch_id, session_id=row.id, public_id=public_id,
                        source_key=source_key, movement_kind="MANUAL_" + direction,
                        direction=direction, amount=amount, reason=reason,
                        recorded_by_user_id=g.web_user.id, occurred_at_utc=now_utc()))
                    db().commit(); flash("Drawer movement recorded once.", "success")
                elif action == "close":
                    row = active(lock=True)
                    if not row: raise ValueError("No open POS session")
                    counted = _money(request.form.get("counted_cash"), "counted cash")
                    row.counted_cash = counted
                    row.variance = counted - Decimal(str(row.expected_cash))
                    row.status = "CLOSED"; row.open_user_id = None; row.closed_at_utc = now_utc()
                    db().commit(); flash("POS session closed and reconciled.", "success")
                else: raise ValueError("Invalid POS session action")
            except (ValueError, PermissionError, IntegrityError) as exc:
                db().rollback(); flash(str(getattr(exc, "orig", exc)), "error")
            return redirect(url_for("pos_session_page"))
        row = active()
        branches = db().scalars(select(Branch).where(Branch.company_id == g.web_user.company_id,
            Branch.id.in_(branch_ids(g.web_user)),Branch.is_active.is_(True)).order_by(Branch.name)).all()
        movements = [] if not row else db().scalars(select(CloudDrawerMovement).where(
            CloudDrawerMovement.company_id == g.web_user.company_id,
            CloudDrawerMovement.session_id == row.id).order_by(CloudDrawerMovement.id.desc())).all()
        movement_totals={"cash_sales":Decimal("0"),"cash_refunds":Decimal("0"),"cash_in":Decimal("0"),"cash_out":Decimal("0")}
        for movement in movements:
            amount=Decimal(str(movement.amount))
            if movement.movement_kind in {"QUICK_SALE_CASH","DINE_IN_CASH"}:movement_totals["cash_sales"]+=amount
            elif movement.movement_kind=="SALE_REFUND":movement_totals["cash_refunds"]+=amount
            elif movement.movement_kind=="MANUAL_IN":movement_totals["cash_in"]+=amount
            elif movement.movement_kind=="MANUAL_OUT":movement_totals["cash_out"]+=amount
        history = db().scalars(select(CloudPosSession).where(
            CloudPosSession.company_id == g.web_user.company_id,
            CloudPosSession.user_id == g.web_user.id).order_by(CloudPosSession.id.desc()).limit(20)).all()
        return render_template("pos_session.html", session_row=row, branches=branches,
                               movements=movements, movement_totals=movement_totals, history=history, command_id=str(uuid.uuid4()))
