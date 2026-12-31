"""Dashboard and reporting routes for Constix."""

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.constix.dependencies import (
    ConstixContext,
    get_accessible_project,
    get_constix_context,
)
from app.constix.models import (
    DailyProgress,
    Expense,
    ExpenseCategory,
    ProgressActivity,
    Project,
    ProjectMember,
    ProjectStatus,
)
from app.constix.schemas import (
    CategoryExpenseBreakdown,
    DashboardSummaryResponse,
    ExpenseReportResponse,
    ProjectDashboardResponse,
)
from app.database import get_db
from app.models import UserRole

router = APIRouter(prefix="/api/v1/dashboard", tags=["constix-dashboard"])


def _accessible_project_ids_subquery(ctx: ConstixContext):
    query = select(Project.id).where(
        Project.tenant_id == ctx.tenant_id,
        Project.is_archived.is_(False),
    )
    if ctx.user.role == UserRole.USER.value:
        query = query.join(
            ProjectMember, ProjectMember.project_id == Project.id
        ).where(
            ProjectMember.user_id == ctx.user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    return query


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> DashboardSummaryResponse:
    project_ids = _accessible_project_ids_subquery(ctx)

    projects_query = select(Project).where(Project.id.in_(project_ids))
    projects = list(db.scalars(projects_query))

    total_projects = len(projects)
    active_projects = sum(1 for p in projects if p.status == ProjectStatus.ACTIVE.value)
    completed_projects = sum(1 for p in projects if p.status == ProjectStatus.COMPLETED.value)
    total_budget = sum((p.estimated_budget for p in projects), Decimal("0.00"))

    total_expenses = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.tenant_id == ctx.tenant_id,
            Expense.project_id.in_(project_ids),
            Expense.is_archived.is_(False),
        )
    ) or Decimal("0.00")
    total_expenses = Decimal(str(total_expenses))

    return DashboardSummaryResponse(
        total_projects=total_projects,
        active_projects=active_projects,
        completed_projects=completed_projects,
        total_budget=total_budget,
        total_expenses=total_expenses,
        remaining_budget=total_budget - total_expenses,
    )


@router.get("/projects/{project_id}", response_model=ProjectDashboardResponse)
def get_project_dashboard(
    project_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> ProjectDashboardResponse:
    project = get_accessible_project(db, ctx, project_id)

    total_expenses = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.tenant_id == ctx.tenant_id,
            Expense.project_id == project.id,
            Expense.is_archived.is_(False),
        )
    ) or Decimal("0.00")
    total_expenses = Decimal(str(total_expenses))

    breakdown_rows = db.execute(
        select(
            ExpenseCategory.id,
            ExpenseCategory.name,
            func.coalesce(func.sum(Expense.amount), 0).label("total_amount"),
        )
        .join(Expense, Expense.category_id == ExpenseCategory.id)
        .where(
            Expense.tenant_id == ctx.tenant_id,
            Expense.project_id == project.id,
            Expense.is_archived.is_(False),
        )
        .group_by(ExpenseCategory.id, ExpenseCategory.name)
        .order_by(ExpenseCategory.name)
    ).all()

    breakdown = [
        CategoryExpenseBreakdown(
            category_id=row.id,
            category_name=row.name,
            total_amount=Decimal(str(row.total_amount)),
        )
        for row in breakdown_rows
    ]

    latest_report = db.scalar(
        select(DailyProgress)
        .options(selectinload(DailyProgress.activities))
        .where(
            DailyProgress.tenant_id == ctx.tenant_id,
            DailyProgress.project_id == project.id,
            DailyProgress.is_archived.is_(False),
        )
        .order_by(DailyProgress.report_date.desc(), DailyProgress.id.desc())
        .limit(1)
    )

    recent_activities = list(
        db.scalars(
            select(ProgressActivity)
            .join(DailyProgress, DailyProgress.id == ProgressActivity.progress_id)
            .where(
                DailyProgress.tenant_id == ctx.tenant_id,
                DailyProgress.project_id == project.id,
                DailyProgress.is_archived.is_(False),
            )
            .order_by(DailyProgress.report_date.desc(), ProgressActivity.id.desc())
            .limit(10)
        )
    )

    return ProjectDashboardResponse(
        project=project,
        estimated_budget=project.estimated_budget,
        total_expenses=total_expenses,
        remaining_budget=project.estimated_budget - total_expenses,
        expense_category_breakdown=breakdown,
        latest_progress_report=latest_report,
        recent_activities=recent_activities,
    )


@router.get("/reports/expenses", response_model=ExpenseReportResponse)
def get_expense_report(
    project_id: Optional[int] = Query(default=None),
    category_id: Optional[int] = Query(default=None),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> ExpenseReportResponse:
    project_ids = _accessible_project_ids_subquery(ctx)

    filters = [
        Expense.tenant_id == ctx.tenant_id,
        Expense.project_id.in_(project_ids),
        Expense.is_archived.is_(False),
    ]
    if project_id is not None:
        filters.append(Expense.project_id == project_id)
    if category_id is not None:
        filters.append(Expense.category_id == category_id)
    if date_from is not None:
        filters.append(Expense.expense_date >= date_from)
    if date_to is not None:
        filters.append(Expense.expense_date <= date_to)

    total_expenses = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(*filters)
    ) or Decimal("0.00")
    total_expenses = Decimal(str(total_expenses))

    breakdown_rows = db.execute(
        select(
            ExpenseCategory.id,
            ExpenseCategory.name,
            func.coalesce(func.sum(Expense.amount), 0).label("total_amount"),
        )
        .join(Expense, Expense.category_id == ExpenseCategory.id)
        .where(*filters)
        .group_by(ExpenseCategory.id, ExpenseCategory.name)
        .order_by(ExpenseCategory.name)
    ).all()

    breakdown = [
        CategoryExpenseBreakdown(
            category_id=row.id,
            category_name=row.name,
            total_amount=Decimal(str(row.total_amount)),
        )
        for row in breakdown_rows
    ]

    return ExpenseReportResponse(
        total_expenses=total_expenses,
        category_breakdown=breakdown,
    )
