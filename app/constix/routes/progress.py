"""Daily construction progress routes for Constix."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.constix.dependencies import (
    ConstixContext,
    get_accessible_project,
    get_constix_context,
    require_constix_admin,
)
from app.constix.models import DailyProgress, ProgressActivity, ProjectMember
from app.constix.schemas import (
    DailyProgressCreate,
    DailyProgressResponse,
    DailyProgressUpdate,
)
from app.database import get_db
from app.models import UserRole

router = APIRouter(prefix="/api/v1/progress", tags=["constix-progress"])


def _get_accessible_progress(
    db: Session,
    ctx: ConstixContext,
    progress_id: int,
    *,
    include_archived: bool = False,
) -> DailyProgress:
    query = (
        select(DailyProgress)
        .options(selectinload(DailyProgress.activities))
        .where(
            DailyProgress.id == progress_id,
            DailyProgress.tenant_id == ctx.tenant_id,
        )
    )
    if not include_archived:
        query = query.where(DailyProgress.is_archived.is_(False))
    report = db.scalar(query)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Daily progress report not found",
        )

    if ctx.user.role == UserRole.USER.value:
        membership = db.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == report.project_id,
                ProjectMember.user_id == ctx.user.id,
                ProjectMember.tenant_id == ctx.tenant_id,
            )
        )
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Daily progress report not found",
            )
    return report


@router.get("/", response_model=list[DailyProgressResponse])
def list_progress_reports(
    project_id: Optional[int] = Query(default=None),
    report_date: Optional[date] = Query(default=None),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[DailyProgress]:
    query = (
        select(DailyProgress)
        .options(selectinload(DailyProgress.activities))
        .where(DailyProgress.tenant_id == ctx.tenant_id)
    )
    if not include_archived:
        query = query.where(DailyProgress.is_archived.is_(False))
    if ctx.user.role == UserRole.USER.value:
        query = query.join(
            ProjectMember, ProjectMember.project_id == DailyProgress.project_id
        ).where(
            ProjectMember.user_id == ctx.user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    if project_id is not None:
        query = query.where(DailyProgress.project_id == project_id)
    if report_date is not None:
        query = query.where(DailyProgress.report_date == report_date)
    if date_from is not None:
        query = query.where(DailyProgress.report_date >= date_from)
    if date_to is not None:
        query = query.where(DailyProgress.report_date <= date_to)
    return list(db.scalars(query.order_by(DailyProgress.report_date.desc(), DailyProgress.id.desc())))


@router.get("/{progress_id}", response_model=DailyProgressResponse)
def get_progress_report(
    progress_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> DailyProgress:
    return _get_accessible_progress(db, ctx, progress_id)


@router.post("/", response_model=DailyProgressResponse, status_code=status.HTTP_201_CREATED)
def create_progress_report(
    request: DailyProgressCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> DailyProgress:
    project = get_accessible_project(db, ctx, request.project_id)
    existing = db.scalar(
        select(DailyProgress).where(
            DailyProgress.project_id == project.id,
            DailyProgress.report_date == request.report_date,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A progress report already exists for this project and date",
        )
    report = DailyProgress(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        project_id=project.id,
        report_date=request.report_date,
        workers_count=request.workers_count,
        weather=request.weather,
        description=request.description,
        created_by=ctx.user.id,
        activities=[
            ProgressActivity(
                activity_name=act.activity_name.strip(),
                description=act.description,
                completion_percentage=act.completion_percentage,
                status=act.status.value,
                remarks=act.remarks,
            )
            for act in request.activities
        ],
    )
    db.add(report)
    db.commit()
    return _get_accessible_progress(db, ctx, report.id)


@router.put("/{progress_id}", response_model=DailyProgressResponse)
def update_progress_report(
    progress_id: int,
    request: DailyProgressUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> DailyProgress:
    report = _get_accessible_progress(db, ctx, progress_id)
    updates = request.model_dump(exclude_unset=True)
    activities_data = updates.pop("activities", None)

    for field, value in updates.items():
        setattr(report, field, value)

    if activities_data is not None:
        report.activities.clear()
        for act in request.activities or []:
            report.activities.append(
                ProgressActivity(
                    activity_name=act.activity_name.strip(),
                    description=act.description,
                    completion_percentage=act.completion_percentage,
                    status=act.status.value,
                    remarks=act.remarks,
                )
            )

    db.commit()
    return _get_accessible_progress(db, ctx, report.id)


@router.delete("/{progress_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_progress_report(
    progress_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> None:
    report = _get_accessible_progress(db, ctx, progress_id)
    report.is_archived = True
    db.commit()
