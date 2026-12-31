"""Expense management routes for Constix."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.constix.dependencies import (
    ConstixContext,
    get_accessible_project,
    get_constix_context,
    require_constix_admin,
)
from app.constix.models import Expense, ExpenseCategory, PaymentMode, ProjectMember
from app.constix.schemas import (
    ExpenseCreate,
    ExpenseResponse,
    ExpenseUpdate,
    PaginatedExpensesResponse,
)
from app.database import get_db
from app.models import UserRole

router = APIRouter(prefix="/api/v1/expenses", tags=["constix-expenses"])


def _get_customer_category(db: Session, tenant_id: int, category_id: int) -> ExpenseCategory:
    category = db.scalar(
        select(ExpenseCategory).where(
            ExpenseCategory.id == category_id,
            ExpenseCategory.tenant_id == tenant_id,
            ExpenseCategory.is_active.is_(True),
        )
    )
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Expense category not found or inactive",
        )
    return category


def _get_accessible_expense(
    db: Session,
    ctx: ConstixContext,
    expense_id: int,
    *,
    include_archived: bool = False,
) -> Expense:
    query = select(Expense).where(
        Expense.id == expense_id,
        Expense.tenant_id == ctx.tenant_id,
    )
    if not include_archived:
        query = query.where(Expense.is_archived.is_(False))
    expense = db.scalar(query)
    if expense is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")

    if ctx.user.role == UserRole.USER.value:
        membership = db.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == expense.project_id,
                ProjectMember.user_id == ctx.user.id,
                ProjectMember.tenant_id == ctx.tenant_id,
            )
        )
        if membership is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    return expense


@router.get("/", response_model=PaginatedExpensesResponse)
def list_expenses(
    project_id: Optional[int] = Query(default=None),
    category_id: Optional[int] = Query(default=None),
    expense_date_from: Optional[date] = Query(default=None),
    expense_date_to: Optional[date] = Query(default=None),
    payment_mode: Optional[PaymentMode] = Query(default=None),
    include_archived: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> PaginatedExpensesResponse:
    query = select(Expense).where(Expense.tenant_id == ctx.tenant_id)
    if not include_archived:
        query = query.where(Expense.is_archived.is_(False))
    if ctx.user.role == UserRole.USER.value:
        query = query.join(
            ProjectMember, ProjectMember.project_id == Expense.project_id
        ).where(
            ProjectMember.user_id == ctx.user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    if project_id is not None:
        query = query.where(Expense.project_id == project_id)
    if category_id is not None:
        query = query.where(Expense.category_id == category_id)
    if expense_date_from is not None:
        query = query.where(Expense.expense_date >= expense_date_from)
    if expense_date_to is not None:
        query = query.where(Expense.expense_date <= expense_date_to)
    if payment_mode is not None:
        query = query.where(Expense.payment_mode == payment_mode.value)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = list(
        db.scalars(
            query.order_by(Expense.expense_date.desc(), Expense.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return PaginatedExpensesResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{expense_id}", response_model=ExpenseResponse)
def get_expense(
    expense_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> Expense:
    return _get_accessible_expense(db, ctx, expense_id)


@router.post("/", response_model=ExpenseResponse, status_code=status.HTTP_201_CREATED)
def create_expense(
    request: ExpenseCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Expense:
    project = get_accessible_project(db, ctx, request.project_id)
    category = _get_customer_category(db, ctx.tenant_id, request.category_id)
    expense = Expense(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        project_id=project.id,
        category_id=category.id,
        amount=request.amount,
        description=request.description,
        expense_date=request.expense_date,
        payment_mode=request.payment_mode.value,
        reference_number=request.reference_number,
        receipt_url=request.receipt_url,
        created_by=ctx.user.id,
    )
    db.add(expense)
    db.commit()
    db.refresh(expense)
    return expense


@router.put("/{expense_id}", response_model=ExpenseResponse)
def update_expense(
    expense_id: int,
    request: ExpenseUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Expense:
    expense = _get_accessible_expense(db, ctx, expense_id)
    updates = request.model_dump(exclude_unset=True)
    if "category_id" in updates and updates["category_id"] is not None:
        _get_customer_category(db, ctx.tenant_id, updates["category_id"])
    if "payment_mode" in updates and updates["payment_mode"] is not None:
        updates["payment_mode"] = updates["payment_mode"].value

    for field, value in updates.items():
        setattr(expense, field, value)
    db.commit()
    db.refresh(expense)
    return expense


@router.delete("/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_expense(
    expense_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> None:
    expense = _get_accessible_expense(db, ctx, expense_id)
    expense.is_archived = True
    db.commit()
