from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import NotFound
from app.models import HealthcarePlan, HealthcarePlanItem, User, UserExpense
from app.schemas.api import ExpenseIn, ExpenseOut, PlanIn, PlanItemIn, PlanOut
from app.services import export_service

router = APIRouter(prefix="/plans", tags=["plans"])


def _totals(db: Session, plan: HealthcarePlan) -> dict:
    items = plan.items or []
    estimated = sum((i.estimated_cost or 0) for i in items)
    item_ids = [i.id for i in items]
    expenses = (
        db.scalars(
            select(UserExpense).where(
                UserExpense.user_id == plan.user_id,
                UserExpense.plan_item_id.in_(item_ids),
                UserExpense.kind == "actual",
            )
        ).all()
        if item_ids
        else []
    )
    items_with_linked_expenses = {e.plan_item_id for e in expenses if e.plan_item_id}
    item_actual = sum(
        (i.actual_cost or 0) for i in items if i.id not in items_with_linked_expenses
    )
    expense_actual = sum(e.amount for e in expenses)
    actual = item_actual + expense_actual
    has_budget = plan.budget is not None
    return {
        "items": len(items),
        "estimated": round(estimated, 2),
        "actual": round(actual, 2),
        "budget": plan.budget,
        "remaining": round(plan.budget - actual, 2) if has_budget else None,
        "progress_percent": round(100 * actual / plan.budget, 1) if (plan.budget and plan.budget > 0) else None,
        "currency": "INR",
    }


def _plan_payload(db: Session, plan: HealthcarePlan) -> dict:
    return {
        "id": plan.id,
        "title": plan.title,
        "description": plan.description,
        "budget": plan.budget,
        "currency": plan.currency,
        "status": plan.status,
        "start_date": plan.start_date,
        "end_date": plan.end_date,
        "created_at": plan.created_at,
        "items": [
            {"id": i.id, "plan_id": i.plan_id, "kind": i.kind, "title": i.title,
             "service_id": i.service_id, "provider_id": i.provider_id, "due_date": i.due_date,
             "estimated_cost": i.estimated_cost, "actual_cost": i.actual_cost,
             "status": i.status, "notes": i.notes}
            for i in (plan.items or [])
        ],
        "totals": _totals(db, plan),
    }


@router.get("")
def list_plans(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plans = db.scalars(select(HealthcarePlan).where(HealthcarePlan.user_id == user.id)
                       .order_by(HealthcarePlan.created_at.desc())).all()
    return {"plans": [_plan_payload(db, p) for p in plans]}


@router.post("", status_code=201)
def create_plan(payload: PlanIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plan = HealthcarePlan(user_id=user.id, **payload.model_dump())
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return _plan_payload(db, plan)


@router.get("/{plan_id}")
def get_plan(plan_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plan = db.get(HealthcarePlan, plan_id)
    if not plan or plan.user_id != user.id:
        raise NotFound("Plan not found")
    return _plan_payload(db, plan)


@router.put("/{plan_id}")
def update_plan(plan_id: str, payload: PlanIn, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    plan = db.get(HealthcarePlan, plan_id)
    if not plan or plan.user_id != user.id:
        raise NotFound("Plan not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(plan, field, value)
    db.commit()
    db.refresh(plan)
    return _plan_payload(db, plan)


@router.delete("/{plan_id}", status_code=204)
def delete_plan(plan_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plan = db.get(HealthcarePlan, plan_id)
    if not plan or plan.user_id != user.id:
        raise NotFound("Plan not found")
    db.delete(plan)
    db.commit()
    return None


@router.post("/{plan_id}/items", status_code=201)
def add_item(plan_id: str, payload: PlanItemIn, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    plan = db.get(HealthcarePlan, plan_id)
    if not plan or plan.user_id != user.id:
        raise NotFound("Plan not found")
    item = HealthcarePlanItem(plan_id=plan.id, **payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(plan)
    return _plan_payload(db, plan)


@router.put("/{plan_id}/items/{item_id}")
def update_item(plan_id: str, item_id: str, payload: PlanItemIn, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    plan = db.get(HealthcarePlan, plan_id)
    if not plan or plan.user_id != user.id:
        raise NotFound("Plan not found")
    item = db.get(HealthcarePlanItem, item_id)
    if not item or item.plan_id != plan.id:
        raise NotFound("Plan item not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    db.commit()
    db.refresh(plan)
    return _plan_payload(db, plan)


@router.delete("/{plan_id}/items/{item_id}", status_code=204)
def delete_item(plan_id: str, item_id: str, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    plan = db.get(HealthcarePlan, plan_id)
    if not plan or plan.user_id != user.id:
        raise NotFound("Plan not found")
    item = db.get(HealthcarePlanItem, item_id)
    if not item or item.plan_id != plan.id:
        raise NotFound("Plan item not found")
    db.delete(item)
    db.commit()
    return None


@router.get("/{plan_id}/export.csv")
def export_csv(plan_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plan = db.get(HealthcarePlan, plan_id)
    if not plan or plan.user_id != user.id:
        raise NotFound("Plan not found")
    rows = [
        {"incurred_on": i.due_date, "label": i.title, "category": i.kind,
         "kind": "estimated" if i.estimated_cost and not i.actual_cost else "actual",
         "amount": i.actual_cost if i.actual_cost is not None else (i.estimated_cost or 0),
         "notes": i.notes}
        for i in plan.items
    ]
    return Response(content=export_service.expenses_csv(rows), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="pulseline-plan-{plan.id}.csv"'})


@router.get("/{plan_id}/export.pdf")
def export_pdf(plan_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plan = db.get(HealthcarePlan, plan_id)
    if not plan or plan.user_id != user.id:
        raise NotFound("Plan not found")
    rows = [
        {"incurred_on": i.due_date, "label": i.title, "category": i.kind,
         "kind": "estimated" if i.estimated_cost and not i.actual_cost else "actual",
         "amount": i.actual_cost if i.actual_cost is not None else (i.estimated_cost or 0)}
        for i in plan.items
    ]
    totals = _totals(db, plan)
    pdf = export_service.expense_summary_pdf(user_name=user.full_name, plan_title=plan.title,
                                             budget=plan.budget, rows=rows, totals=totals)
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="pulseline-plan-{plan.id}.pdf"'})


expense_router = APIRouter(prefix="/expenses", tags=["plans"])


@expense_router.get("")
def list_expenses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(UserExpense).where(UserExpense.user_id == user.id)
                      .order_by(UserExpense.created_at.desc())).all()
    return {"expenses": [ExpenseOut.model_validate(r) for r in rows],
            "totals": {
                "actual": round(sum(r.amount for r in rows if r.kind == "actual"), 2),
                "estimated": round(sum(r.amount for r in rows if r.kind == "estimated"), 2),
            }}


@expense_router.post("", status_code=201)
def add_expense(payload: ExpenseIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.plan_item_id:
        item = db.get(HealthcarePlanItem, payload.plan_item_id)
        plan = db.get(HealthcarePlan, item.plan_id) if item else None
        if not item or not plan or plan.user_id != user.id:
            raise NotFound("Plan item not found")
    expense = UserExpense(user_id=user.id, **payload.model_dump())
    db.add(expense)
    db.commit()
    return ExpenseOut.model_validate(expense)


@expense_router.delete("/{expense_id}", status_code=204)
def delete_expense(expense_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    expense = db.get(UserExpense, expense_id)
    if not expense or expense.user_id != user.id:
        raise NotFound("Expense not found")
    db.delete(expense)
    db.commit()
    return None
