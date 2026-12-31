"""Attachment metadata routes for Constix (external storage ready)."""

from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constix.dependencies import (
    ConstixContext,
    get_accessible_project,
    get_constix_context,
    require_constix_admin,
)
from app.constix.models import (
    Attachment,
    AttachmentEntityType,
    DailyProgress,
    Expense,
    ProjectMember,
)
from app.constix.schemas import AttachmentCreate, AttachmentResponse
from app.database import get_db
from app.models import UserRole

router = APIRouter(prefix="/api/v1/attachments", tags=["constix-attachments"])

ALLOWED_FILE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "application/pdf",
}


def _validate_related_entity(
    db: Session,
    tenant_id: int,
    project_id: int,
    entity_type: AttachmentEntityType,
    entity_id: int,
) -> None:
    if entity_type == AttachmentEntityType.PROJECT:
        valid = entity_id == project_id
    elif entity_type == AttachmentEntityType.EXPENSE:
        valid = db.scalar(
            select(Expense.id).where(
                Expense.id == entity_id,
                Expense.tenant_id == tenant_id,
                Expense.project_id == project_id,
            )
        ) is not None
    else:
        valid = db.scalar(
            select(DailyProgress.id).where(
                DailyProgress.id == entity_id,
                DailyProgress.tenant_id == tenant_id,
                DailyProgress.project_id == project_id,
            )
        ) is not None
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Related record not found",
        )


def _get_accessible_attachment(
    db: Session,
    ctx: ConstixContext,
    attachment_id: int,
) -> Attachment:
    attachment = db.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.tenant_id == ctx.tenant_id,
        )
    )
    if attachment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")

    if ctx.user.role == UserRole.USER.value:
        membership = db.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == attachment.project_id,
                ProjectMember.user_id == ctx.user.id,
                ProjectMember.tenant_id == ctx.tenant_id,
            )
        )
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found"
            )
    return attachment


@router.get("/", response_model=list[AttachmentResponse])
def list_attachments(
    project_id: Optional[int] = Query(default=None),
    related_entity_type: Optional[AttachmentEntityType] = Query(default=None),
    related_entity_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[Attachment]:
    query = select(Attachment).where(Attachment.tenant_id == ctx.tenant_id)
    if ctx.user.role == UserRole.USER.value:
        query = query.join(
            ProjectMember, ProjectMember.project_id == Attachment.project_id
        ).where(
            ProjectMember.user_id == ctx.user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    if project_id is not None:
        query = query.where(Attachment.project_id == project_id)
    if related_entity_type is not None:
        query = query.where(Attachment.related_entity_type == related_entity_type.value)
    if related_entity_id is not None:
        query = query.where(Attachment.related_entity_id == related_entity_id)
    return list(db.scalars(query.order_by(Attachment.created_at.desc())))


@router.get("/{attachment_id}", response_model=AttachmentResponse)
def get_attachment(
    attachment_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> Attachment:
    return _get_accessible_attachment(db, ctx, attachment_id)


@router.post("/", response_model=AttachmentResponse, status_code=status.HTTP_201_CREATED)
def register_attachment(
    request: AttachmentCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> Attachment:
    project = get_accessible_project(db, ctx, request.project_id)
    _validate_related_entity(
        db,
        ctx.tenant_id,
        project.id,
        request.related_entity_type,
        request.related_entity_id,
    )
    file_type = request.file_type.strip().lower()
    if file_type not in ALLOWED_FILE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_FILE_TYPES))}",
        )
    safe_name = request.file_name.strip().replace("/", "_").replace("\\", "_")
    storage_key = (
        f"constix/{ctx.tenant_id}/{project.id}/"
        f"{request.related_entity_type.value.lower()}/{uuid4().hex}_{safe_name}"
    )
    attachment = Attachment(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        project_id=project.id,
        related_entity_type=request.related_entity_type.value,
        related_entity_id=request.related_entity_id,
        file_name=safe_name,
        file_type=file_type,
        file_size=request.file_size,
        storage_key=storage_key,
        uploaded_by=ctx.user.id,
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)
    return attachment


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(
    attachment_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> None:
    attachment = _get_accessible_attachment(db, ctx, attachment_id)
    db.delete(attachment)
    db.commit()
