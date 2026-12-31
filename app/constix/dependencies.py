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
from app.models import ConstixTenant, ConstixTenantMember
from app.routes.applications import can_access_application


@dataclass(frozen=True)
class ConstixContext:
    user: User
    tenant_id: int
    # Kept only for legacy owner checks and the old customer_id storage column.
    customer_id: int
    owner_admin_id: int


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


def get_constix_context(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_constix_access),
) -> ConstixContext:
    membership = db.scalar(
        select(ConstixTenantMember)
        .join(ConstixTenant, ConstixTenant.id == ConstixTenantMember.tenant_id)
        .where(
            ConstixTenantMember.user_id == current_user.id,
            ConstixTenant.is_active.is_(True),
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active Constix tenant membership",
        )
    tenant = db.get(ConstixTenant, membership.tenant_id)
    owner = db.get(User, tenant.owner_admin_id) if tenant is not None else None
    valid_member = bool(
        tenant is not None
        and owner is not None
        and owner.role == UserRole.ADMIN.value
        and (
            (current_user.role == UserRole.ADMIN.value and owner.id == current_user.id)
            or (
                current_user.role == UserRole.USER.value
                and current_user.created_by == owner.id
            )
        )
    )
    if not valid_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No valid customer context for Constix access",
        )
    return ConstixContext(
        user=current_user,
        tenant_id=membership.tenant_id,
        customer_id=tenant.owner_admin_id,
        owner_admin_id=tenant.owner_admin_id,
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
        Project.tenant_id == ctx.tenant_id,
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
                ProjectMember.tenant_id == ctx.tenant_id,
            )
        )
        if membership is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    return project
