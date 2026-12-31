"""Authorization and tenant-isolation dependencies for Constix."""

from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.constix.models import Project, ProjectMember
from app.core.config import settings
from app.database import get_db
from app.models import Application, User, UserRole
from app.routes.applications import can_access_application


@dataclass(frozen=True)
class ConstixContext:
    user: User
    customer_id: int


def require_constix_access(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    application = db.scalar(
        select(Application).where(Application.app_id == settings.constix_app_id)
    )
    if application is None or not can_access_application(db, current_user, application):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Constix application access denied",
        )
    return current_user


def resolve_customer_id(user: User) -> int:
    if user.role == UserRole.ADMIN.value:
        return user.id
    if (
        user.role == UserRole.USER.value
        and user.created_by is not None
        and user.creator is not None
        and user.creator.role == UserRole.ADMIN.value
    ):
        return user.created_by
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="No valid customer context for Constix access",
    )


def get_constix_context(
    current_user: User = Depends(require_constix_access),
) -> ConstixContext:
    return ConstixContext(
        user=current_user,
        customer_id=resolve_customer_id(current_user),
    )


def require_constix_admin(
    ctx: ConstixContext = Depends(get_constix_context),
) -> ConstixContext:
    if ctx.user.role != UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Constix Admin access required",
        )
    return ctx


def get_accessible_project(
    db: Session,
    ctx: ConstixContext,
    project_id: int,
    *,
    include_archived: bool = False,
) -> Project:
    query = select(Project).where(
        Project.id == project_id,
        Project.customer_id == ctx.customer_id,
    )
    if not include_archived:
        query = query.where(Project.is_archived.is_(False))
    project = db.scalar(query)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    if ctx.user.role == UserRole.USER.value:
        membership = db.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == ctx.user.id,
            )
        )
        if membership is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    return project
