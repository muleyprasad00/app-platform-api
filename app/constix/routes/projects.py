"""Project management routes for Constix."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constix.dependencies import (
    ConstixContext,
    get_accessible_project,
    get_constix_context,
    require_constix_admin,
)
from app.constix.models import Project, ProjectMember, ProjectStatus
from app.constix.numbering import generate_tenant_number
from app.constix.schemas import (
    ProjectCreate,
    ProjectMemberCreate,
    ProjectMemberResponse,
    ProjectResponse,
    ProjectStatusUpdate,
    ProjectUpdate,
)
from app.database import get_db
from app.models import ConstixTenantMember, User, UserRole

router = APIRouter(prefix="/api/v1/projects", tags=["constix-projects"])


@router.get("/", response_model=list[ProjectResponse])
def list_projects(
    status_filter: Optional[ProjectStatus] = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[Project]:
    query = select(Project).where(Project.tenant_id == ctx.tenant_id)
    if not include_archived:
        query = query.where(Project.is_archived.is_(False))
    if status_filter is not None:
        query = query.where(Project.status == status_filter.value)
    if ctx.user.role == UserRole.USER.value:
        query = query.join(
            ProjectMember, ProjectMember.project_id == Project.id
        ).where(
            ProjectMember.user_id == ctx.user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    return list(db.scalars(query.order_by(Project.created_at.desc())))


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> Project:
    return get_accessible_project(db, ctx, project_id)


@router.post("/", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    request: ProjectCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Project:
    project = Project(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        name=request.name.strip(),
        project_code=generate_tenant_number(
            db, ctx.tenant_id, "PROJECT", "projectCodePrefix", "PRJ"
        ),
        description=request.description,
        location=request.location,
        start_date=request.start_date,
        expected_end_date=request.expected_end_date,
        actual_end_date=request.actual_end_date,
        estimated_budget=request.estimated_budget,
        status=request.status.value,
        created_by=ctx.user.id,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.put("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: int,
    request: ProjectUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Project:
    project = get_accessible_project(db, ctx, project_id)
    updates = request.model_dump(exclude_unset=True)
    if "status" in updates and updates["status"] is not None:
        updates["status"] = updates["status"].value
    if "name" in updates and updates["name"] is not None:
        updates["name"] = updates["name"].strip()

    for field, value in updates.items():
        setattr(project, field, value)
    db.commit()
    db.refresh(project)
    return project


@router.patch("/{project_id}/status", response_model=ProjectResponse)
def update_project_status(
    project_id: int,
    request: ProjectStatusUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Project:
    project = get_accessible_project(db, ctx, project_id)
    project.status = request.status.value
    db.commit()
    db.refresh(project)
    return project


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_project_member(
    project_id: int,
    request: ProjectMemberCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> ProjectMemberResponse:
    project = get_accessible_project(db, ctx, project_id)
    target_user = db.scalar(
        select(User)
        .join(ConstixTenantMember, ConstixTenantMember.user_id == User.id)
        .where(
            User.id == request.user_id,
            User.role == UserRole.USER.value,
            User.created_by == ctx.owner_admin_id,
            User.is_active.is_(True),
            ConstixTenantMember.tenant_id == ctx.tenant_id,
        )
    )
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Eligible user not found for this customer",
        )
    existing = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == target_user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already assigned to this project",
        )
    member = ProjectMember(
        project_id=project.id,
        tenant_id=ctx.tenant_id,
        user_id=target_user.id,
        assigned_by=ctx.user.id,
    )
    db.add(member)
    db.commit()
    db.refresh(member)
    return ProjectMemberResponse(
        id=member.id,
        project_id=member.project_id,
        user_id=member.user_id,
        assigned_by=member.assigned_by,
        created_at=member.created_at,
        user_name=target_user.name,
        user_email=target_user.email,
    )


@router.get("/{project_id}/members", response_model=list[ProjectMemberResponse])
def list_project_members(
    project_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[ProjectMemberResponse]:
    project = get_accessible_project(db, ctx, project_id)
    rows = db.execute(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.project_id == project.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
        .order_by(User.name)
    ).all()
    return [
        ProjectMemberResponse(
            id=member.id,
            project_id=member.project_id,
            user_id=member.user_id,
            assigned_by=member.assigned_by,
            created_at=member.created_at,
            user_name=user.name,
            user_email=user.email,
        )
        for member, user in rows
    ]


@router.delete(
    "/{project_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_project_member(
    project_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> None:
    project = get_accessible_project(db, ctx, project_id)
    member = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user_id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    )
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project member not found",
        )
    db.delete(member)
    db.commit()


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_project(
    project_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> None:
    project = get_accessible_project(db, ctx, project_id)
    project.is_archived = True
    db.commit()
