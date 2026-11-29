"""Owner-facing API consumed by the VyaparVaani Owner Agent (Google ADK on Vertex AI Agent Engine,
surfaced inside Gemini Enterprise).

The counter voice agent (Gemini Live) runs the shop floor; this API lets the owner, from Gemini
Enterprise, see what the voice agent did, decide pending credit approvals, chase udhaar and restock.
Every write is audited with actor_type=GEMINI_ENTERPRISE_AGENT.

Auth: `Authorization: Bearer <ENTERPRISE_AGENT_TOKEN>`. Disabled (503) while the token is unset.
Responses are compact on purpose: they are fed to an LLM, so every field costs tokens.
"""
import hmac
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.errors import AgentError
from app.api.v1.endpoints.approvals import resolve_and_notify
from app.core.config import settings
from app.core.database import get_db
from app.models.models import (
    Approval, ApprovalStatus, AuditLog, Customer, LedgerEntry, MovementType, Order, Organization, Payment,
    WorkflowRun, WorkflowStep,
)
from app.services.bi_service import BIService
from app.services.customer_service import CustomerService
from app.services.inventory_service import InventoryService

ACTOR = "GEMINI_ENTERPRISE_AGENT"


def require_agent_token(authorization: Optional[str] = Header(None)) -> None:
    expected = settings.ENTERPRISE_AGENT_TOKEN
    if not expected:
        raise HTTPException(503, "Enterprise agent API is disabled: set ENTERPRISE_AGENT_TOKEN.")
    supplied = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(401, "Invalid or missing agent token.")


router = APIRouter(dependencies=[Depends(require_agent_token)])


def _agent_error(e: AgentError) -> HTTPException:
    return HTTPException(404 if e.code.endswith("NOT_FOUND") else 409, e.to_dict())


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.replace(tzinfo=dt.tzinfo or timezone.utc).isoformat(timespec="minutes") if dt else None


def _days_since(dt: Optional[datetime]) -> Optional[int]:
    if not dt:
        return None
    dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).days


# ---------------------------------------------------------------- read
async def _pending_approvals(db: AsyncSession) -> List[Dict[str, Any]]:
    rows = (await db.execute(
        select(Approval).where(Approval.status == ApprovalStatus.PENDING.value).order_by(desc(Approval.created_at))
    )).scalars().all()
    out = []
    for a in rows:
        cust = await db.get(Customer, a.customer_id) if a.customer_id else None
        order = await db.get(Order, a.order_id) if a.order_id else None
        out.append({
            "approval_id": a.id,
            "order_number": order.order_number if order else None,
            "customer": cust.name if cust else None,
            "amount": order.total_amount if order else None,
            "items": [f"{i.quantity:g} {i.product.unit} {i.product.name}" for i in order.items] if order else [],
            "reason": a.reason,
            "risk_level": a.risk_level,
            "customer_outstanding": cust.outstanding_balance if cust else None,
            "customer_credit_limit": cust.credit_limit if cust else None,
            "credit_assessment": await _credit_profile(db, cust, order.total_amount if order else 0.0) if cust else None,
            "raised_at": _iso(a.created_at),
        })
    return out


async def _credit_profile(db: AsyncSession, c: Customer, new_amount: float = 0.0) -> Dict[str, Any]:
    """Repayment behaviour from the khata plus a deterministic, explainable recommendation.

    The owner agent presents this; the owner decides. Rules (thresholds are in settings):
      red flags   - no payment for > CREDIT_STALE_DAYS, repaid < CREDIT_MIN_REPAY_RATIO of last-90-day
                    credit, projected balance > CREDIT_HARD_CAP_RATIO x limit
      green flags - >= 2 payments in 90 days and repaid >= 80% of credit taken
      decision    - 2+ red -> REJECT; 1 red -> ASK_PART_PAYMENT (collect enough now to stay within the
                    limit); else APPROVE
    """
    since = datetime.now(timezone.utc) - timedelta(days=90)
    sales_90 = (await db.execute(select(func.coalesce(func.sum(LedgerEntry.amount), 0.0)).where(
        LedgerEntry.customer_id == c.id, LedgerEntry.entry_type == "DEBIT", LedgerEntry.created_at >= since,
    ))).scalar()
    pay_rows = (await db.execute(select(Payment.amount, Payment.created_at).where(
        Payment.customer_id == c.id, Payment.amount > 0, Payment.created_at >= since,
    ))).all()
    paid_90 = sum(a for a, _ in pay_rows)
    last_paid = (await db.execute(select(func.max(Payment.created_at)).where(
        Payment.customer_id == c.id, Payment.amount > 0))).scalar()
    history = (await db.execute(
        select(Approval.status, func.count(Approval.id)).where(
            Approval.customer_id == c.id, Approval.status != ApprovalStatus.PENDING.value,
        ).group_by(Approval.status)
    )).all()
    past = {s: n for s, n in history}

    projected = c.outstanding_balance + (new_amount or 0.0)
    repay_ratio = round(paid_90 / sales_90, 2) if sales_90 else None
    days_idle = _days_since(last_paid)
    red, green = [], []
    if days_idle is None or days_idle > settings.CREDIT_STALE_DAYS:
        red.append(f"no payment in the last {days_idle} days" if days_idle is not None else "no payment on record")
    if repay_ratio is not None and repay_ratio < settings.CREDIT_MIN_REPAY_RATIO:
        red.append(f"repaid only {int(repay_ratio * 100)}% of credit taken in 90 days")
    if c.credit_limit and projected > settings.CREDIT_HARD_CAP_RATIO * c.credit_limit:
        red.append(f"balance would reach {int(100 * projected / c.credit_limit)}% of the limit")
    if len(pay_rows) >= 2 and (repay_ratio is None or repay_ratio >= 0.8):
        green.append(f"{len(pay_rows)} payments in 90 days")
    if repay_ratio is not None and repay_ratio >= 0.8:
        green.append(f"repaid {int(repay_ratio * 100)}% of recent credit")
    if past.get(ApprovalStatus.APPROVED.value):
        green.append(f"{past[ApprovalStatus.APPROVED.value]} earlier over-limit orders approved")

    over_limit = max(0.0, projected - c.credit_limit)
    if len(red) >= 2:
        decision = "REJECT"
    elif red and over_limit > 0:
        decision = "ASK_PART_PAYMENT"
    else:
        decision = "APPROVE"
    return {
        "customer": c.name, "outstanding": c.outstanding_balance, "credit_limit": c.credit_limit,
        "new_amount": new_amount or 0.0, "projected_balance": round(projected, 2),
        "credit_taken_90d": round(sales_90, 2), "paid_90d": round(paid_90, 2), "payments_90d": len(pay_rows),
        "repay_ratio_90d": repay_ratio, "days_since_last_payment": days_idle,
        "past_owner_decisions": past,
        "recommendation": {
            "decision": decision,
            "collect_now_to_stay_within_limit": round(over_limit, 2) if decision == "ASK_PART_PAYMENT" else 0.0,
            "red_flags": red, "green_flags": green,
            "basis": "rule-based on the khata; the owner makes the final call",
        },
    }


async def _debtors(db: AsyncSession, limit: int) -> List[Dict[str, Any]]:
    last_pay = (select(Payment.customer_id, func.max(Payment.created_at).label("last_paid"))
                .where(Payment.amount > 0).group_by(Payment.customer_id).subquery())
    rows = (await db.execute(
        select(Customer, last_pay.c.last_paid)
        .outerjoin(last_pay, last_pay.c.customer_id == Customer.id)
        .where(Customer.outstanding_balance > 0)
        .order_by(desc(Customer.outstanding_balance)).limit(limit)
    )).all()
    return [{
        "customer": c.name, "phone": c.phone, "outstanding": c.outstanding_balance, "credit_limit": c.credit_limit,
        "utilization_percent": round(100 * c.outstanding_balance / c.credit_limit, 1) if c.credit_limit else None,
        "days_since_last_payment": _days_since(last_paid),
    } for c, last_paid in rows]


def _reorder_plan(item: Dict[str, Any]) -> Dict[str, Any]:
    # Refill to 3x the alert level: a simple, explainable rule the owner can override.
    qty = max(0.0, item["min_stock_alert"] * 3 - item["current_stock"])
    return {"product": item["name"], "unit": item["unit"], "current_stock": item["current_stock"],
            "alert_level": item["min_stock_alert"], "suggested_reorder_qty": qty,
            "estimated_purchase_cost": round(qty * item["purchase_price"], 2)}


@router.get("/briefing")
async def owner_briefing(db: AsyncSession = Depends(get_db)):
    """One call for 'how is my shop doing today?'."""
    metrics = await BIService.get_daily_metrics(db)
    stock = await InventoryService.get_all_products_with_stock(db)
    return {
        "as_of": _iso(datetime.now(timezone.utc)),
        "today": metrics,
        "pending_approvals": await _pending_approvals(db),
        "low_stock": [_reorder_plan(i) for i in stock if i["is_low_stock"]],
        "top_debtors": await _debtors(db, 5),
    }


@router.get("/approvals")
async def list_approvals(db: AsyncSession = Depends(get_db)):
    return {"pending_approvals": await _pending_approvals(db)}


@router.get("/khata/debtors")
async def list_debtors(limit: int = Query(10, ge=1, le=50), db: AsyncSession = Depends(get_db)):
    return {"debtors": await _debtors(db, limit)}


@router.get("/customers/{name}")
async def customer_khata(name: str, db: AsyncSession = Depends(get_db)):
    try:
        c = await CustomerService.resolve_customer(db, name)
    except AgentError as e:
        raise _agent_error(e)
    entries = (await db.execute(
        select(LedgerEntry).where(LedgerEntry.customer_id == c.id).order_by(desc(LedgerEntry.created_at)).limit(10)
    )).scalars().all()
    orders = (await db.execute(
        select(Order).where(Order.customer_id == c.id).order_by(desc(Order.created_at)).limit(5)
    )).scalars().all()
    org = await db.get(Organization, c.org_id)
    return {
        "shop_name": org.name if org else None,
        "customer": c.name, "phone": c.phone, "address": c.address,
        "credit_limit": c.credit_limit, "outstanding": c.outstanding_balance,
        "available_credit": max(0.0, c.credit_limit - c.outstanding_balance),
        "recent_ledger": [{"type": e.entry_type, "amount": e.amount, "balance_after": e.balance_after,
                           "description": e.description, "at": _iso(e.created_at)} for e in entries],
        "recent_orders": [{"order_number": o.order_number, "status": o.status, "amount": o.total_amount,
                           "payment_method": o.payment_method, "at": _iso(o.created_at)} for o in orders],
    }


@router.get("/customers/{name}/credit-profile")
async def credit_profile(name: str, amount: float = Query(0.0, ge=0), db: AsyncSession = Depends(get_db)):
    """Repayment behaviour and a recommendation for extending `amount` more credit."""
    try:
        c = await CustomerService.resolve_customer(db, name)
    except AgentError as e:
        raise _agent_error(e)
    return await _credit_profile(db, c, amount)


def _whatsapp_number(phone: str) -> Optional[str]:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        digits = "91" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    return digits if len(digits) == 12 and digits.startswith("91") else None


class ReminderRequest(BaseModel):
    message: str = Field(..., min_length=5, max_length=1000)
    language: Optional[str] = Field(None, max_length=20)


@router.post("/customers/{name}/reminder")
async def payment_reminder(name: str, body: ReminderRequest, db: AsyncSession = Depends(get_db)):
    """Prepare a WhatsApp payment reminder: returns a click-to-chat link with the owner-approved text and
    audits it. Nothing is sent automatically - the owner taps the link to send from their own WhatsApp."""
    try:
        c = await CustomerService.resolve_customer(db, name)
    except AgentError as e:
        raise _agent_error(e)
    if c.outstanding_balance <= 0:
        raise HTTPException(409, {"success": False, "error_code": "NOTHING_OUTSTANDING",
                                  "error": f"{c.name} has no udhaar outstanding."})
    number = _whatsapp_number(c.phone)
    if not number:
        raise HTTPException(409, {"success": False, "error_code": "INVALID_PHONE",
                                  "error": f"{c.name}'s phone '{c.phone}' is not a valid Indian mobile number."})
    db.add(AuditLog(entity_name="Customer", entity_id=c.id, action="PAYMENT_REMINDER_PREPARED", actor_type=ACTOR,
                    actor_id="owner", payload_after={"outstanding": c.outstanding_balance, "language": body.language,
                                                     "message": body.message}))
    await db.commit()
    return {"success": True, "customer": c.name, "outstanding": c.outstanding_balance,
            "whatsapp_link": f"https://wa.me/{number}?text={quote(body.message)}",
            "note": "Tap the link to open WhatsApp with the message ready; nothing was sent automatically."}


@router.get("/inventory/low-stock")
async def low_stock(db: AsyncSession = Depends(get_db)):
    stock = await InventoryService.get_all_products_with_stock(db)
    plan = [_reorder_plan(i) for i in stock if i["is_low_stock"]]
    return {"low_stock": plan, "total_estimated_cost": round(sum(p["estimated_purchase_cost"] for p in plan), 2)}


@router.get("/activity")
async def agent_activity(limit: int = Query(10, ge=1, le=50), db: AsyncSession = Depends(get_db)):
    """What the counter voice agent did, step by step: the governance / audit view."""
    runs = (await db.execute(select(WorkflowRun).order_by(desc(WorkflowRun.created_at)).limit(limit))).scalars().all()
    out = []
    for r in runs:
        steps = (await db.execute(
            select(WorkflowStep).where(WorkflowStep.workflow_run_id == r.id).order_by(WorkflowStep.step_order)
        )).scalars().all()
        out.append({"workflow": r.workflow_name, "status": r.status, "at": _iso(r.created_at),
                    "steps": [f"[{s.status}] {(s.details or {}).get('full') or s.step_name}" for s in steps]})
    return {"workflow_runs": out}


@router.get("/impact")
async def impact(db: AsyncSession = Depends(get_db)):
    return await BIService.get_impact_metrics(db)


# ---------------------------------------------------------------- write (owner decisions)
class ResolveRequest(BaseModel):
    approved: bool
    note: Optional[str] = Field(None, max_length=500)


@router.post("/approvals/{ref}/resolve")
async def resolve(ref: str, body: ResolveRequest, db: AsyncSession = Depends(get_db)):
    """`ref` is an approval_id or an order number (what the owner is likely to say)."""
    approval = await db.get(Approval, ref)
    if not approval:
        order = (await db.execute(select(Order).where(Order.order_number == ref.strip().upper()))).scalar_one_or_none()
        if order:
            approval = next((a for a in order.approvals if a.status == ApprovalStatus.PENDING.value), None)
    if not approval:
        raise HTTPException(404, {"success": False, "error_code": "APPROVAL_NOT_FOUND",
                                  "error": f"No pending approval for '{ref}'."})
    try:
        res = await resolve_and_notify(db, approval.id, body.approved, body.note, channel="GEMINI_ENTERPRISE")
    except ValueError as e:
        raise HTTPException(409, {"success": False, "error_code": "ALREADY_RESOLVED", "error": str(e)})
    db.add(AuditLog(entity_name="Approval", entity_id=approval.id, action="APPROVED" if body.approved else "REJECTED",
                    actor_type=ACTOR, actor_id="owner", payload_after={"note": body.note, "order_number": res["order_number"]}))
    await db.commit()
    return {"success": True, "status": res["status"], "order_number": res["order_number"],
            "customer": res["customer_name"], "amount": res["total_amount"],
            "customer_outstanding_now": res["updated_outstanding_balance"],
            "counter_notified": True}


class RestockRequest(BaseModel):
    product_name: str
    quantity: float = Field(..., gt=0, le=10000)
    supplier_note: Optional[str] = Field(None, max_length=200)


@router.post("/inventory/restock")
async def restock(body: RestockRequest, db: AsyncSession = Depends(get_db)):
    """Record goods received from a supplier (PURCHASE movement)."""
    try:
        prod, inv = await InventoryService.resolve_product(db, body.product_name)
    except AgentError as e:
        raise _agent_error(e)
    before = inv.current_stock
    inv = await InventoryService.update_stock(db, prod.id, body.quantity, MovementType.PURCHASE,
                                              notes=f"Gemini Enterprise: {body.supplier_note or 'restock'}"[:255])
    db.add(AuditLog(entity_name="Inventory", entity_id=inv.id, action="RESTOCK", actor_type=ACTOR, actor_id="owner",
                    payload_before={"stock": before}, payload_after={"stock": inv.current_stock, "added": body.quantity}))
    await db.commit()
    return {"success": True, "product": prod.name, "unit": prod.unit, "added": body.quantity,
            "stock_before": before, "stock_now": inv.current_stock,
            "is_low_stock": inv.current_stock <= prod.min_stock_alert}
