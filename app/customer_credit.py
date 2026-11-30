"""Immutable customer receivables and idempotent payment operations."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .models import CustomerLedgerEntry, CustomerPaymentRequest, MasterProjection
from .document_numbers import next_document_number

MONEY = Decimal("0.01")
PAYMENT_METHODS = {"CASH", "ONLINE", "CHEQUE"}


class CreditValidationError(ValueError):
    pass


def money(value, label="amount"):
    try: result = Decimal(str(value)).quantize(MONEY)
    except (InvalidOperation, TypeError, ValueError): raise CreditValidationError("Invalid " + label)
    if not result.is_finite(): raise CreditValidationError("Invalid " + label)
    return result


def ledger_balance(session, company_id, customer_global_id, branch_ids=None):
    filters = [CustomerLedgerEntry.company_id == company_id,
        CustomerLedgerEntry.customer_global_id == customer_global_id]
    if branch_ids is not None: filters.append(CustomerLedgerEntry.branch_id.in_(list(branch_ids)))
    debit, credit = session.execute(select(func.coalesce(func.sum(CustomerLedgerEntry.debit),0),
        func.coalesce(func.sum(CustomerLedgerEntry.credit),0)).where(*filters)).one()
    return money(debit) - money(credit)


def post_payment(session, user, allowed_branch_ids, customer_gid, payload):
    if user.role not in {"OWNER","ADMIN","MANAGER"}: raise PermissionError("This role cannot receive payments")
    if not isinstance(payload, dict): raise CreditValidationError("Payment data required")
    key = str(payload.get("idempotency_key") or "").strip()
    if not key or len(key) > 100: raise CreditValidationError("Valid idempotency key required")
    existing = session.scalar(select(CustomerPaymentRequest).where(
        CustomerPaymentRequest.company_id==user.company_id,CustomerPaymentRequest.idempotency_key==key))
    if existing:
        entry=session.get(CustomerLedgerEntry,existing.ledger_entry_id)
        return entry, True
    try: branch_id=int(payload.get("branch_id"))
    except (TypeError,ValueError): raise CreditValidationError("Valid branch required")
    if branch_id not in set(allowed_branch_ids): raise PermissionError("Branch is not permitted")
    customer=session.scalar(select(MasterProjection).where(MasterProjection.company_id==user.company_id,
        MasterProjection.entity_type=="CUSTOMER",MasterProjection.global_id==customer_gid,
        MasterProjection.is_active.is_(True)).with_for_update())
    if not customer: raise CreditValidationError("Customer not found or archived")
    amount=money(payload.get("amount"))
    if amount<=0: raise CreditValidationError("Payment amount must be greater than zero")
    outstanding=ledger_balance(session,user.company_id,customer_gid)
    if amount>outstanding: raise CreditValidationError("Payment cannot exceed outstanding balance")
    method=str(payload.get("payment_method") or "CASH").upper()
    if method not in PAYMENT_METHODS: raise CreditValidationError("Unsupported payment method")
    raw_date=str(payload.get("date") or "").strip()
    try: occurred=datetime.fromisoformat(raw_date).replace(tzinfo=timezone.utc) if raw_date else datetime.now(timezone.utc)
    except ValueError: raise CreditValidationError("Invalid payment date")
    display_number=next_document_number(session,user.company_id,branch_id,"CUSTOMER_PAYMENT","CPAY-")
    reference=str(payload.get("reference") or "").strip()[:100] or display_number
    entry=CustomerLedgerEntry(company_id=user.company_id,branch_id=branch_id,customer_global_id=customer_gid,
        entry_type="PAYMENT_RECEIVED",reference=reference,display_number=display_number,description="Customer payment received",debit=0,
        credit=amount,payment_method=method,notes=str(payload.get("notes") or "")[:1000],
        occurred_at_utc=occurred,created_at_utc=datetime.now(timezone.utc),created_by_user_id=user.id)
    session.add(entry);session.flush()
    session.add(CustomerPaymentRequest(company_id=user.company_id,user_id=user.id,idempotency_key=key,
        ledger_entry_id=entry.id,created_at_utc=datetime.now(timezone.utc)))
    try: session.flush()
    except IntegrityError:
        session.rollback()
        existing=session.scalar(select(CustomerPaymentRequest).where(
            CustomerPaymentRequest.company_id==user.company_id,CustomerPaymentRequest.idempotency_key==key))
        if existing:return session.get(CustomerLedgerEntry,existing.ledger_entry_id),True
        raise
    return entry,False
