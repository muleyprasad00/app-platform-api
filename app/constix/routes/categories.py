"""Expense category management routes for Constix."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constix.dependencies import (
    ConstixContext,
    get_constix_context,
    require_constix_admin,
)
from app.constix.models import DEFAULT_EXPENSE_CATEGORIES, ExpenseCategory
from app.constix.schemas import (
    ExpenseCategoryCreate,
    ExpenseCategoryResponse,
    ExpenseCategoryStatusUpdate,
    ExpenseCategoryUpdate,
)
from app.database import get_db
from app.models import UserRole

router = APIRouter(prefix="/api/v1/expense-categories", tags=["constix-expense-categories"])


def _seed_default_categories_if_empty(
    db: Session, tenant_id: int, owner_admin_id: int
) -> None:
    existing_names = {
        name.upper()
        for name in db.scalars(
            select(ExpenseCategory.name).where(ExpenseCategory.tenant_id == tenant_id)
        )
    }
    missing = [
        (name, description)
        for name, description in DEFAULT_EXPENSE_CATEGORIES
        if name.upper() not in existing_names
    ]
    if missing:
        for name, description in missing:
            db.add(
                ExpenseCategory(
                    customer_id=owner_admin_id,
                    tenant_id=tenant_id,
                    name=name,
                    description=description,
                    is_active=True,
                )
            )
        db.commit()


def _get_customer_category(db: Session, tenant_id: int, category_id: int) -> ExpenseCategory:
    category = db.scalar(
        select(ExpenseCategory).where(
            ExpenseCategory.id == category_id,
            ExpenseCategory.tenant_id == tenant_id,
        )
    )
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Expense category not found",
        )
    return category


@router.get("/", response_model=list[ExpenseCategoryResponse])
def list_expense_categories(
    include_inactive: bool = Query(default=False),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[ExpenseCategory]:
    _seed_default_categories_if_empty(db, ctx.tenant_id, ctx.owner_admin_id)
    query = select(ExpenseCategory).where(ExpenseCategory.tenant_id == ctx.tenant_id)
    if ctx.user.role == UserRole.USER.value or not include_inactive:
        query = query.where(ExpenseCategory.is_active.is_(True))
    return list(db.scalars(query.order_by(ExpenseCategory.name)))


@router.post("/", response_model=ExpenseCategoryResponse, status_code=status.HTTP_201_CREATED)
def create_expense_category(
    request: ExpenseCategoryCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> ExpenseCategory:
    name = request.name.strip().upper()
    existing = db.scalar(
        select(ExpenseCategory).where(
            ExpenseCategory.tenant_id == ctx.tenant_id,
            ExpenseCategory.name == name,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Expense category name already exists for this customer",
        )
    category = ExpenseCategory(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        name=name,
        description=request.description,
        is_active=True,
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


@router.put("/{category_id}", response_model=ExpenseCategoryResponse)
def update_expense_category(
    category_id: int,
    request: ExpenseCategoryUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> ExpenseCategory:
    category = _get_customer_category(db, ctx.tenant_id, category_id)
    updates = request.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] is not None:
        name = updates["name"].strip().upper()
        existing = db.scalar(
            select(ExpenseCategory).where(
                ExpenseCategory.tenant_id == ctx.tenant_id,
                ExpenseCategory.name == name,
                ExpenseCategory.id != category.id,
            )
        )
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Expense category name already exists for this customer",
            )
        updates["name"] = name

    for field, value in updates.items():
        setattr(category, field, value)
    db.commit()
    db.refresh(category)
    return category


@router.patch("/{category_id}/status", response_model=ExpenseCategoryResponse)
def update_expense_category_status(
    category_id: int,
    request: ExpenseCategoryStatusUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> ExpenseCategory:
    category = _get_customer_category(db, ctx.tenant_id, category_id)
    category.is_active = request.is_active
    db.commit()
    db.refresh(category)
    return category


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_expense_category(
    category_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> None:
    category = _get_customer_category(db, ctx.tenant_id, category_id)
    category.is_active = False
    db.commit()
